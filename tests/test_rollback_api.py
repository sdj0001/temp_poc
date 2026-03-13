"""
API-level tests for rollback: signal class selection and request shapes.
No Temporal server required for these tests.
"""
import pytest


def test_signal_class_configurable_prefix():
    """cfg- prefix must use ConfigurableStepWorkflow for signals."""
    from backend.main import _workflow_signal_class
    wf_cls = _workflow_signal_class("cfg-fund_package-abc123")
    assert wf_cls.__name__ == "ConfigurableStepWorkflow"


def test_signal_class_legacy_prefix():
    """Non-cfg workflow_id uses FundPackageWorkflow for signals."""
    from backend.main import _workflow_signal_class
    wf_cls = _workflow_signal_class("fund-pkg-abc123")
    assert wf_cls.__name__ == "FundPackageWorkflow"


def test_start_by_config_missing_config_returns_404():
    """start-by-config returns 404 when config file does not exist."""
    from fastapi.testclient import TestClient
    from backend.main import app
    client = TestClient(app)
    r = client.post(
        "/workflows/start-by-config",
        json={"workflow_type": "nonexistent_config_xyz", "params": {}},
    )
    assert r.status_code == 404
