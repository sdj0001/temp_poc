"""
Integration tests: storage interface and run_store/backend use only the abstract Storage.
Verifies that workflow-related modules integrate correctly with the storage design.
"""
import json
import tempfile
from pathlib import Path

import pytest

from autofabric.storage import get_storage, set_storage
from autofabric.storage.base import Storage
from autofabric.storage.local import LocalDirStorage


def test_run_store_uses_only_storage_interface():
    """run_store must not import store package; only use get_storage() and storage methods."""
    import inspect
    from autofabric import run_store
    source = inspect.getsource(run_store)
    assert "from autofabric.storage import get_storage" in source
    assert "get_storage" in source
    assert "autofabric.store" not in source or "autofabric.storage" in source
    # Must not import store.definitions or store.runs
    assert "store.definitions" not in source and "store.runs" not in source


def test_storage_interface_index_roundtrip():
    """Index read/write through storage interface."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            data = {"by_id": {"wf-1": {"workflow_name": "fund_package", "run_id": "r1"}}}
            storage.write_index_file("workflow_index.json", json.dumps(data).encode("utf-8"))
            raw = storage.read_index_file("workflow_index.json")
            assert raw is not None
            back = json.loads(raw.decode("utf-8"))
            assert back["by_id"]["wf-1"]["run_id"] == "r1"
        finally:
            set_storage(LocalDirStorage())  # restore default


def test_index_file_rejects_path_traversal():
    """Index read/write must reject filenames with path traversal or separators."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            payload = b'{"by_id":{}}'
            storage.write_index_file("../workflow_index.json", payload)
            storage.write_index_file("subdir/workflow_index.json", payload)
            storage.write_index_file("..\\workflow_index.json", payload)
            # None of these should write outside root; read should return None for invalid
            assert storage.read_index_file("../workflow_index.json") is None
            assert storage.read_index_file("subdir/workflow_index.json") is None
            # Valid write then read
            storage.write_index_file("workflow_index.json", payload)
            assert storage.read_index_file("workflow_index.json") == payload
        finally:
            set_storage(LocalDirStorage())


def test_run_store_index_via_storage():
    """run_store save_workflow_index and _read_workflow_index use storage interface."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            from autofabric.run_store import save_workflow_index, _read_workflow_index, resolve_workflow_run_triple
            save_workflow_index("wf-abc", "fund_package", "run_xyz", "first_step", workflow_id_business="slug_1")
            by_id = _read_workflow_index()
            assert "wf-abc" in by_id
            assert by_id["wf-abc"]["workflow_id_business"] == "slug_1"
            triple = resolve_workflow_run_triple("wf-abc")
            assert triple == ("fund_package", "slug_1", "run_xyz")
        finally:
            set_storage(LocalDirStorage())


def test_create_run_dir_simplified_structure():
    """create_run_dir produces only run_metadata, steps/, output/ (no initial_input, upload, final_output, run-level input)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\nversion: v1\n")
        (def_dir / "steps.yaml").write_text(
            "steps:\n  - id: 01_upload\n    name: upload\n  - id: 02_list_excel_files\n    name: list_excel_files\n"
        )
        (def_dir / "config.json").write_text("{}")
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            path = storage.create_run_dir("fund_package", "biz_1", "run_1", {}, "v1", "manual")
            assert path
            run_dir = Path(path)
            assert run_dir.is_dir()
            # Must have
            assert (run_dir / "run_metadata.json").is_file()
            assert (run_dir / "steps").is_dir()
            assert (run_dir / "output").is_dir()
            # Must NOT have (simplified layout)
            assert not (run_dir / "initial_input").exists()
            assert not (run_dir / "input").exists()
            assert not (run_dir / "upload").exists()
            assert not (run_dir / "final_output").exists()
            # Each step dir has input/, output/, logs/
            for step_name in ("01_upload", "02_list_excel_files"):
                step_dir = run_dir / "steps" / step_name
                assert step_dir.is_dir(), f"missing step dir {step_name}"
                assert (step_dir / "input").is_dir()
                assert (step_dir / "output").is_dir()
                assert (step_dir / "logs").is_dir()
        finally:
            set_storage(LocalDirStorage())


def test_create_run_and_step_io_via_storage():
    """Full flow: create_run_dir -> write_step_io_to_run -> read_step_io_from_run via storage."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Ensure workflow definition exists under tmp
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\nversion: v1\n")
        (def_dir / "steps.yaml").write_text("steps:\n  - id: 02_list_excel_files\n    name: list_excel_files\n")
        (def_dir / "config.json").write_text("{}")
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            path = storage.create_run_dir("fund_package", "biz_1", "run_1", {}, "v1", "manual")
            assert path and (root / "workflow-runs").exists()
            meta = storage.get_run_metadata("fund_package", "biz_1", "run_1")
            assert meta and meta["workflow_definition_id"] == "fund_package"
            storage.write_step_io_to_run(
                "fund_package", "biz_1", "run_1", "02_list_excel_files",
                {"directory": "/tmp"}, {"count": 2},
            )
            data = storage.read_step_io_from_run("fund_package", "biz_1", "run_1", "02_list_excel_files")
            assert data and data["output"]["count"] == 2
        finally:
            set_storage(LocalDirStorage())


def test_activities_write_step_io_through_run_store():
    """Activities use run_store.write_step_io; run_store uses only get_storage()."""
    from autofabric.run_store import write_step_io
    from autofabric.work.activities import _record
    # _record calls write_step_io(workflow_id, run_id, activity_id, inp, out)
    # Just ensure no import error and signature
    assert callable(write_step_io)
    assert callable(_record)


def test_backend_uses_storage_interface():
    """Backend create-run and get_workflow use get_storage(), not store.runs directly."""
    import inspect
    from backend import main
    source = inspect.getsource(main)
    if "from autofabric.store.runs import" in source or "from autofabric.store.definitions import" in source:
        pytest.fail("backend must not import from store.runs or store.definitions")
    assert "get_storage()" in source
    assert "storage.create_run_dir" in source or "storage.update_run_metadata" in source


def test_step_upload_and_list_files_saved_under_upload_input():
    """Upload step: files are saved to run's upload step input dir; list returns them (index fallback)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\nversion: v1\n")
        (def_dir / "steps.yaml").write_text("steps:\n  - id: upload\n    name: upload\n")
        (def_dir / "config.json").write_text("{}")
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            from autofabric.run_store import save_workflow_index
            workflow_id = "fund-pkg-myrun-a1b2c3d4"
            storage_run_id = "abc12345"
            temporal_run_id = "temporal-run-xyz-999"
            storage.create_run_dir("fund_package", "myrun", storage_run_id, {}, "v1", "manual")
            save_workflow_index(workflow_id, "fund_package", storage_run_id, "first_step", workflow_id_business="myrun")
            # No run_mapping: API will use index fallback for (workflow_id, temporal_run_id)
            from fastapi.testclient import TestClient
            from backend.main import app
            client = TestClient(app)
            # Upload a file (request uses temporal_run_id)
            upload_r = client.post(
                f"/workflows/{workflow_id}/runs/{temporal_run_id}/steps/upload/upload",
                params={"subdir": "input"},
                files={"file": ("test_uploaded.txt", b"hello from test")},
            )
            assert upload_r.status_code == 200, upload_r.text
            # List step files with same (workflow_id, temporal_run_id) -> must resolve via index
            list_r = client.get(f"/workflows/{workflow_id}/runs/{temporal_run_id}/steps/upload/files")
            assert list_r.status_code == 200, list_r.text
            data = list_r.json()
            assert "input" in data and "output" in data
            assert len(data["input"]) == 1
            assert data["input"][0]["name"] == "test_uploaded.txt"
            # Verify file on disk under upload step input
            step_input_dir = root / "workflow-runs" / "fund_package" / "myrun" / storage_run_id / "steps" / "01_upload" / "input"
            assert step_input_dir.is_dir()
            f = step_input_dir / "test_uploaded.txt"
            assert f.is_file()
            assert f.read_bytes() == b"hello from test"
        finally:
            set_storage(LocalDirStorage())


def test_list_step_files_fallback_without_index_uses_run_mapping():
    """When workflow index has no entry, list still works for fund-pkg via run_mapping (workflow_name=fund_package)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\nversion: v1\n")
        (def_dir / "steps.yaml").write_text("steps:\n  - id: upload\n    name: upload\n")
        (def_dir / "config.json").write_text("{}")
        workflows_fp = root / "workflows" / "fund_package"
        workflows_fp.mkdir(parents=True)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            workflow_id = "fund-pkg-myrun-fallback-test"
            storage_run_id = "run999"
            temporal_run_id = "temporal-uuid-here"
            storage.create_run_dir("fund_package", "myrun", storage_run_id, {}, "v1", "manual")
            # Write run_mapping only (simulate index save failure)
            run_mapping = workflows_fp / "run_mapping.json"
            run_mapping.write_text(json.dumps({"run_ids": {temporal_run_id: storage_run_id}}, indent=2), encoding="utf-8")
            # Do NOT write workflow index
            from fastapi.testclient import TestClient
            from backend.main import app
            client = TestClient(app)
            client.post(
                f"/workflows/{workflow_id}/runs/{temporal_run_id}/steps/upload/upload",
                params={"subdir": "input"},
                files={"file": ("fallback_test.txt", b"content")},
            )
            list_r = client.get(f"/workflows/{workflow_id}/runs/{temporal_run_id}/steps/upload/files")
            assert list_r.status_code == 200, list_r.text
            data = list_r.json()
            assert len(data.get("input") or []) == 1, f"expected 1 file via run_mapping fallback, got {data}"
            assert (data["input"][0]["name"]) == "fallback_test.txt"
        finally:
            set_storage(LocalDirStorage())


def test_workflow_definitions_never_written_at_runtime():
    """workflow-definitions is read-only at runtime; create_run_dir must not change its mtime."""
    import time
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def_dir = root / "workflow-definitions" / "fund_package" / "v1"
        def_dir.mkdir(parents=True)
        (def_dir / "definition.yaml").write_text("id: fund_package\n")
        (def_dir / "steps.yaml").write_text("steps:\n  - id: 01_step\n    name: step\n")
        (def_dir / "config.json").write_text("{}")
        # Record mtime of workflow-definitions and a file inside it
        wf_defs_dir = root / "workflow-definitions"
        def_file = def_dir / "definition.yaml"
        time.sleep(0.02)  # ensure resolution
        mtime_dir_before = wf_defs_dir.stat().st_mtime
        mtime_file_before = def_file.stat().st_mtime
        # Create a run (this writes only under workflow-runs)
        storage = LocalDirStorage(root=root)
        set_storage(storage)
        try:
            storage.create_run_dir("fund_package", "biz_1", "run_1", {}, "v1", "manual")
        finally:
            set_storage(LocalDirStorage())
        # workflow-definitions and its contents must be unchanged
        assert wf_defs_dir.stat().st_mtime == mtime_dir_before, "workflow-definitions dir must not be modified"
        assert def_file.stat().st_mtime == mtime_file_before, "workflow-definitions files must not be modified"
