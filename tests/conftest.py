"""The API defaults to SECURE authentication (fail closed). Most API tests authenticate with the legacy X-User / X-Role
headers, which are only trusted in the explicit dev-insecure mode, so they opt in here. Tests that exercise real
authentication (tests/test_security.py) switch back to secure mode themselves."""
import pytest


@pytest.fixture(autouse=True)
def _dev_insecure_auth_for_header_tests(monkeypatch):
    monkeypatch.setenv("IPO_AUTH_MODE", "dev-insecure")
