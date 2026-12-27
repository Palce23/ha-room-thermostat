"""Test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def mock_bluetooth_adapters():
    """Skip the unrelated Bluetooth setup."""
    yield


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Load the integration from this repository."""
