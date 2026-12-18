# SPDX-License-Identifier: GPL-2.0-or-later
"""The Processing provider and the parameters of its algorithms."""

from __future__ import annotations

from typing import Any

import pytest

EXPECTED_PARAMETERS = {
    "parcelvigor:compute_ndvi": {
        "CONNECTION": "providerconnection",
        "SCHEMA": "databaseschema",
        "START_DATE": "datetime",
        "END_DATE": "datetime",
        "MAX_CLOUD": "number",
        "COMMUNE": "string",
        "OUTPUT": "sink",
    },
    "parcelvigor:vigor_drop": {
        "CONNECTION": "providerconnection",
        "SCHEMA": "databaseschema",
        "YEAR": "number",
        "THRESHOLD": "number",
        "OUTPUT": "sink",
    },
}


def test_provider_registers_both_algorithms(provider: Any) -> None:
    assert provider.id() == "parcelvigor"
    ids = sorted(algorithm.id() for algorithm in provider.algorithms())
    assert ids == sorted(EXPECTED_PARAMETERS)


@pytest.mark.parametrize("algorithm_id", sorted(EXPECTED_PARAMETERS))
def test_parameters_have_the_expected_names_and_types(provider: Any, algorithm_id: str) -> None:
    from qgis.core import QgsApplication

    algorithm = QgsApplication.processingRegistry().algorithmById(algorithm_id)
    types = {p.name(): p.type() for p in algorithm.parameterDefinitions()}
    assert types == EXPECTED_PARAMETERS[algorithm_id]
    assert algorithm.displayName()
    assert len(algorithm.shortHelpString()) > 100
    assert algorithm.group() == "Vegetation vigor"


def test_default_values_are_sensible(provider: Any) -> None:
    from qgis.core import QgsApplication, QgsProcessingParameterDefinition

    registry = QgsApplication.processingRegistry()
    compute = registry.algorithmById("parcelvigor:compute_ndvi")
    assert compute.parameterDefinition("SCHEMA").defaultValue() == "parcelvigor"
    assert compute.parameterDefinition("MAX_CLOUD").defaultValue() == 40.0
    optional = QgsProcessingParameterDefinition.FlagOptional
    assert compute.parameterDefinition("COMMUNE").flags() & optional
    drop = registry.algorithmById("parcelvigor:vigor_drop")
    assert drop.parameterDefinition("THRESHOLD").defaultValue() == 15.0
    assert drop.parameterDefinition("THRESHOLD").minimum() == pytest.approx(0.1)
