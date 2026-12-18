# SPDX-License-Identifier: GPL-2.0-or-later
"""What the QParcelVigor algorithms share: parameters, settings, logging."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingParameterDatabaseSchema,
    QgsProcessingParameterProviderConnection,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon

from ..connections import POSTGRES_PROVIDER, QgisConnectionError, connection_dsn
from ..dependencies import install_hint, missing_modules
from ..resources import ICON_PATH

TRANSLATION_CONTEXT = "QParcelVigor"
DEFAULT_SCHEMA = "parcelvigor"


def tr(text: str) -> str:
    """Translate a user-visible string of the algorithms.

    Args:
        text: English source text.

    Returns:
        The translation for the current locale, or the text itself.
    """
    return QCoreApplication.translate(TRANSLATION_CONTEXT, text)


class _FeedbackHandler(logging.Handler):
    """Shows the pipeline's log records in the Processing log panel."""

    def __init__(self, feedback: QgsProcessingFeedback) -> None:
        super().__init__(level=logging.INFO)
        self._feedback = feedback

    def emit(self, record: logging.LogRecord) -> None:
        message = self.format(record)
        if record.levelno >= logging.WARNING:
            self._feedback.pushWarning(message)
        else:
            self._feedback.pushInfo(message)


@contextmanager
def forward_logs(feedback: QgsProcessingFeedback) -> Iterator[None]:
    """Forward ``parcelvigor`` log records to the feedback while running.

    Args:
        feedback: Feedback of the running algorithm.

    Yields:
        Nothing; the handler is removed on exit.
    """
    handler = _FeedbackHandler(feedback)
    package_logger = logging.getLogger("parcelvigor")
    previous_level = package_logger.level
    package_logger.addHandler(handler)
    package_logger.setLevel(logging.INFO)
    try:
        yield
    finally:
        package_logger.removeHandler(handler)
        package_logger.setLevel(previous_level)


def database_failure(exc: Exception, connection: str) -> QgsProcessingException:
    """Turn a database error into a message that makes sense inside QGIS.

    The pipeline's own hint about ``PV_DB_DSN`` concerns the command-line tool
    and is dropped. A refused login points to the QGIS connection settings.

    Args:
        exc: Error raised by the pipeline or by psycopg.
        connection: Name of the QGIS connection in use.

    Returns:
        The exception to raise.
    """
    lines = [line for line in str(exc).strip().splitlines() if "PV_DB_DSN" not in line]
    message = "\n".join(lines)
    if "password" in message.lower():
        message += "\n" + tr(
            "Check the user name and password of the QGIS connection {name}: in the "
            "Browser panel, right-click it, choose Edit Connection, enter them and tick "
            "Store, or select an authentication configuration."
        ).format(name=connection)
    return QgsProcessingException(message)


class ParcelVigorAlgorithm(QgsProcessingAlgorithm):
    """Base class with the connection and schema parameters."""

    CONNECTION = "CONNECTION"
    SCHEMA = "SCHEMA"
    # Set by settings(), used in error messages.
    connection_name = ""

    def tr(self, text: str) -> str:
        """Translate a user-visible string."""
        return tr(text)

    def createInstance(self) -> QgsProcessingAlgorithm:
        """Return a new instance, as Processing requires for each run."""
        return type(self)()

    def group(self) -> str:
        """Display name of the algorithm group."""
        return self.tr("Vegetation vigor")

    def groupId(self) -> str:
        """Identifier of the algorithm group."""
        return "vigor"

    def icon(self) -> QIcon:
        """Icon shown in the toolbox."""
        return QIcon(str(ICON_PATH))

    def helpUrl(self) -> str:
        """Address of the user guide."""
        return "https://github.com/ahlamAC235/qparcelvigor/blob/main/docs/user_guide.md"

    def add_database_parameters(self) -> None:
        """Declare the connection and schema parameters."""
        self.addParameter(
            QgsProcessingParameterProviderConnection(
                self.CONNECTION, self.tr("PostGIS connection"), POSTGRES_PROVIDER
            )
        )
        self.addParameter(
            QgsProcessingParameterDatabaseSchema(
                self.SCHEMA,
                self.tr("Schema"),
                connectionParameterName=self.CONNECTION,
                defaultValue=DEFAULT_SCHEMA,
            )
        )

    def require(self, requirements: dict[str, str]) -> None:
        """Stop with an installation hint if a Python package is missing.

        Args:
            requirements: Import names mapped to pip names.

        Raises:
            QgsProcessingException: Something is missing.
        """
        missing = missing_modules(requirements)
        if missing:
            raise QgsProcessingException(install_hint(missing))

    def settings(self, parameters: dict[str, Any], context: QgsProcessingContext) -> Any:
        """Pipeline settings for the chosen connection and schema.

        Args:
            parameters: Algorithm parameters.
            context: Processing context.

        Returns:
            A ``parcelvigor.config.Settings`` instance.

        Raises:
            QgsProcessingException: The connection or the schema is unusable.
        """
        from parcelvigor.config import Settings
        from parcelvigor.errors import ConfigurationError

        name = self.parameterAsConnectionName(parameters, self.CONNECTION, context)
        self.connection_name = name
        schema = self.parameterAsSchema(parameters, self.SCHEMA, context) or DEFAULT_SCHEMA
        try:
            return Settings.from_env().replace(db_dsn=connection_dsn(name), db_schema=schema)
        except (QgisConnectionError, ConfigurationError) as exc:
            raise QgsProcessingException(str(exc)) from exc
