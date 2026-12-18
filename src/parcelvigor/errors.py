# SPDX-License-Identifier: GPL-2.0-or-later
"""Exceptions raised by parcelvigor.

Everything derives from :class:`ParcelVigorError`, so callers such as the CLI
or the QGIS plugin can report any expected failure with a single ``except``
clause and let genuine bugs propagate.
"""


class ParcelVigorError(Exception):
    """Base class of every error raised on purpose by parcelvigor."""


class ConfigurationError(ParcelVigorError):
    """A setting is missing or has an unusable value."""


class DatabaseError(ParcelVigorError):
    """The database cannot be reached or rejected an operation."""


class ParcelLoadError(ParcelVigorError):
    """A cadastral file cannot be read or does not have the expected layout."""


class StacSearchError(ParcelVigorError):
    """The STAC catalogue could not be queried, even after retries."""


class RasterReadError(ParcelVigorError):
    """A Sentinel-2 asset could not be opened or read."""


class PipelineCancelledError(ParcelVigorError):
    """The caller asked the pipeline to stop before it finished.

    Attributes:
        partial_report: What had been done before the stop, when known. Its
            type is ``parcelvigor.pipeline.PipelineReport``.
    """

    def __init__(self, message: str, partial_report: object | None = None) -> None:
        """Create the error.

        Args:
            message: Explanation for the user.
            partial_report: Work completed before the stop.
        """
        super().__init__(message)
        self.partial_report = partial_report
