"""
FastAPI backend: start workflows, list runs, get execution detail (steps), signal approval.
"""
import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from utils.workflow_status import normalize_workflow_status

# Config: path to defaults.json (relative to temporal root)
_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_DEFAULTS_PATH = _CONFIG_DIR / "defaults.json"


@asynccontextmanager
async def _backend_lifespan(app: FastAPI):
    """Temporal client lifecycle; overridable via TEMPORAL_HOST / TEMPORAL_PORT."""
    global _temporal_client
    from temporalio.client import Client
    host = os.environ.get("TEMPORAL_HOST", "localhost")
    port = int(os.environ.get("TEMPORAL_PORT", "7233"))
    try:
        _temporal_client = await Client.connect(f"{host}:{port}")
    except Exception as e:
        _temporal_client = None
        logging.getLogger("uvicorn.error").warning(
            "Temporal 未连接 (%s:%s)，工作流 API 将返回 503。请先启动 Temporal 与 Worker。错误: %s",
            host, port, e,
        )
    yield


# Temporal client is set in lifespan
app = FastAPI(title="AutoFabric API", version="0.1.0", lifespan=_backend_lifespan)


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    """Return 500 with error detail so UI can show it; always log traceback. Let HTTPException pass through."""
    if isinstance(exc, HTTPException):
        raise exc
    from fastapi.responses import JSONResponse
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc), "type": type(exc).__name__},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Will be set in lifespan
_temporal_client = None


def _task_queue() -> str:
    """Task queue for Temporal; overridable via TEMPORAL_TASK_QUEUE."""
    return os.environ.get("TEMPORAL_TASK_QUEUE", "autofabric-task-queue")

# Step I/O reported by worker (workflow_id -> activity_id -> {"input", "output"})
_step_io_store: Dict[str, Dict[str, Dict[str, Any]]] = {}

# Replay-from-step: new workflow_id -> { initial_start_index, initial_step_outputs, rollback_step_ids }
# Used when get_workflow is called before worker has run (query times out) so we can still show full steps list
_replay_context_store: Dict[str, Dict[str, Any]] = {}


def _load_workflow_config(workflow_type: str) -> Dict[str, Any]:
    """Load workflow config from config/{workflow_type}.json. Raises FileNotFoundError if missing."""
    path = _CONFIG_DIR / f"{workflow_type.strip()}.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_defaults_config() -> Dict[str, str]:
    """Load default input_dir / work_dir from config file. Paths in file are relative to temporal root."""
    base = os.environ.get("AUTOFABRIC_BASE") or str(_CONFIG_DIR.parent)
    path = os.environ.get("AUTOFABRIC_DEFAULTS_CONFIG") or str(_DEFAULTS_PATH)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {"default_input_dir": "input", "default_work_dir": "work"}
    base_path = Path(base).resolve()
    input_dir = data.get("default_input_dir", "input")
    work_dir = data.get("default_work_dir", "work")
    return {
        "input_dir": str(base_path / input_dir) if not Path(input_dir).is_absolute() else input_dir,
        "work_dir": str(base_path / work_dir) if not Path(work_dir).is_absolute() else work_dir,
    }


# --- Pydantic models for API ---
class PrepareStartRequest(BaseModel):
    """Prepare a new run: create staging dirs, return workflow_id for upload and start. (Legacy; prefer create-run.)"""
    run_name: Optional[str] = None  # default: workflow_type + date
    workflow_type: str = "fund_package"


class CreateRunRequest(BaseModel):
    """Create a new run: create run dirs (e.g. upload/input), start workflow (waits at upload step), return ids."""
    run_name: Optional[str] = None
    workflow_type: str = "fund_package"


class FundPackageStartRequest(BaseModel):
    """Start FundPackageWorkflow. With workflow_id (from prepare-start), dirs are from storage."""
    workflow_id: Optional[str] = None  # when set, input_dir/work_dir from storage staging
    run_name: Optional[str] = None
    input_dir: Optional[str] = None  # required if workflow_id not set (legacy)
    work_dir: Optional[str] = None
    expected_file_count: int = 4
    fund_name_cell: str = "B3"
    zip_path: Optional[str] = None


class StartByConfigRequest(BaseModel):
    """Start a config-driven workflow. workflow_type = config file name (e.g. fund_package)."""
    workflow_type: str
    params: Dict[str, Any]


class StartFromStepRequest(BaseModel):
    """Re-run from a step: start a new workflow using a completed run's params and step outputs up to step_index."""
    source_workflow_id: str
    step_index: int  # 0-based; new run will execute from this step (and use outputs of steps 0..step_index-1)


class ReviewSignalRequest(BaseModel):
    approved: bool
    run_id: Optional[str] = None
    resume_from_step: Optional[str] = None  # when rejecting: rollback to this step, then wait for continue
    comments: Optional[str] = None


class ContinueSignalRequest(BaseModel):
    run_id: Optional[str] = None
    comments: Optional[str] = None


class UploadCompleteSignalRequest(BaseModel):
    run_id: Optional[str] = None


class ZipPasswordSignalRequest(BaseModel):
    run_id: Optional[str] = None
    password: str = ""


class CleanupRequest(BaseModel):
    """Cleanup old workflow runs. keep=0 deletes all completed (and optionally running)."""
    keep: int = 2  # number of most recent completed to keep; 0 = delete all completed
    delete_running: bool = False  # when True and keep=0, also terminate running workflows


class StepIORecord(BaseModel):
    """Body for recording activity input/output (sent by worker)."""
    activity_id: str
    input: Optional[Any] = None
    output: Optional[Any] = None


def _default_run_name(workflow_type: str) -> str:
    """Default run name: workflow_type + date."""
    from datetime import datetime
    return f"{workflow_type}_{datetime.now().strftime('%Y-%m-%d_%H%M')}"


def _slug(s: str) -> str:
    """Safe for workflow_id segment."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s)) or "run"


def _get_client():
    if _temporal_client is None:
        raise HTTPException(
            status_code=503,
            detail="Temporal 未连接。请先启动 Temporal Server（如 docker run -d -p 7233:7233 temporalio/auto-setup）并启动 Worker（python -m autofabric.worker）",
        )
    return _temporal_client


# --- Helpers: parse history into steps ---
def _to_serializable(obj: Any) -> Any:
    """Recursively make object JSON-serializable (e.g. for payload decode results)."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [_to_serializable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _to_serializable(v) for k, v in obj.items()}
    try:
        return json.loads(json.dumps(obj, default=str))
    except Exception:
        return str(obj)


def _get_payload_converter():
    from temporalio.converter import CompositePayloadConverter
    return CompositePayloadConverter.default()


def _payloads_to_input(payloads_list) -> Any:
    """Decode activity input (multiple payloads = multiple args)."""
    if not payloads_list:
        return None
    from temporalio.converter import CompositePayloadConverter
    converter = CompositePayloadConverter.default()
    try:
        payloads = list(payloads_list)
        decoded = converter.from_payloads(payloads)
        if not decoded:
            return None
        return _to_serializable(decoded)
    except Exception:
        try:
            decoded = converter.from_payloads([payloads_list[0]])
            return _to_serializable(decoded[0] if decoded else None)
        except Exception:
            return None


# Temporal history event_type enum values (only activity-related)
_EVENT_TYPE_ACTIVITY_SCHEDULED = 10
_EVENT_TYPE_ACTIVITY_COMPLETED = 12
_EVENT_TYPE_ACTIVITY_FAILED = 13


def _parse_history_to_steps(
    history_events: List[Any],
    workflow_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Map Temporal history events to a list of steps. Merge input/output from _step_io_store when present."""
    steps: List[Dict[str, Any]] = []
    scheduled: Dict[int, Dict[str, Any]] = {}  # event_id -> step info
    for event in history_events:
        event_type = getattr(event, "event_type", None)
        try:
            event_type = int(event_type) if event_type is not None else -1
        except (TypeError, ValueError):
            event_type = -1
        event_id = getattr(event, "event_id", 0)

        if event_type == _EVENT_TYPE_ACTIVITY_SCHEDULED:
            attr_sched = getattr(event, "activity_task_scheduled_event_attributes", None)
            if not attr_sched:
                continue
            activity_type = getattr(attr_sched, "activity_type", None)
            if activity_type is not None and hasattr(activity_type, "name"):
                name = activity_type.name
            else:
                name = "activity"
            activity_id = getattr(attr_sched, "activity_id", None) or ""
            scheduled[event_id] = {
                "step_id": str(event_id),
                "activity_id": activity_id,
                "name": name,
                "input": None,
                "output": None,
                "status": "RUNNING",
            }
            payloads = getattr(attr_sched, "input", None)
            if payloads and hasattr(payloads, "payloads") and payloads.payloads:
                try:
                    scheduled[event_id]["input"] = _payloads_to_input(payloads.payloads)
                except Exception:
                    pass
            steps.append(scheduled[event_id])

        elif event_type == _EVENT_TYPE_ACTIVITY_COMPLETED:
            attr_ok = getattr(event, "activity_task_completed_event_attributes", None)
            if not attr_ok:
                continue
            scheduled_id = getattr(attr_ok, "scheduled_event_id", None)
            result = getattr(attr_ok, "result", None)
            out = None
            if result and hasattr(result, "payloads") and result.payloads:
                try:
                    converter = _get_payload_converter()
                    decoded = converter.from_payloads(list(result.payloads))
                    if decoded:
                        out = _to_serializable(decoded[0] if len(decoded) == 1 else decoded)
                except Exception:
                    pass
            if scheduled_id is not None and scheduled_id in scheduled:
                scheduled[scheduled_id]["output"] = out
                scheduled[scheduled_id]["status"] = "COMPLETED"

        elif event_type == _EVENT_TYPE_ACTIVITY_FAILED:
            attr_fail = getattr(event, "activity_task_failed_event_attributes", None)
            if not attr_fail:
                continue
            scheduled_id = getattr(attr_fail, "scheduled_event_id", None)
            failure = getattr(attr_fail, "failure", None)
            msg = str(failure) if failure else "Activity failed"
            if scheduled_id is not None and scheduled_id in scheduled:
                scheduled[scheduled_id]["output"] = {"error": msg}
                scheduled[scheduled_id]["status"] = "FAILED"

    # Merge stored I/O: first from file (work/_runs/{workflow_id}/{run_id}/{activity_id}.json), then in-memory
    if workflow_id and run_id:
        try:
            from autofabric.run_store import read_step_io
            for step in steps:
                aid = step.get("activity_id")
                if not aid:
                    continue
                stored = read_step_io(workflow_id, run_id, aid)
                if stored:
                    if step.get("input") is None and stored.get("input") is not None:
                        step["input"] = stored["input"]
                    if step.get("output") is None and stored.get("output") is not None:
                        step["output"] = stored["output"]
                    # Activity wrote output => treat as COMPLETED even if history COMPLETED event not yet seen
                    if step.get("status") == "RUNNING" and stored.get("output") is not None:
                        step["status"] = "COMPLETED"
        except Exception:
            pass
    if workflow_id and workflow_id in _step_io_store:
        store = _step_io_store[workflow_id]
        for step in steps:
            aid = step.get("activity_id")
            if aid and aid in store:
                if step.get("input") is None and store[aid].get("input") is not None:
                    step["input"] = store[aid]["input"]
                if step.get("output") is None and store[aid].get("output") is not None:
                    step["output"] = store[aid]["output"]
                if step.get("status") == "RUNNING" and store[aid].get("output") is not None:
                    step["status"] = "COMPLETED"
    return steps


async def _get_history_events(handle) -> List[Any]:
    events: List[Any] = []
    async for event in handle.fetch_history_events():
        events.append(event)
    return events


def _history_events_from_handle(handle):
    """Sync-style: run async fetch in event loop (for use in sync context)."""
    import asyncio
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(_get_history_events(handle))


# --- API routes ---
# @app.post("/workflows/prepare-start")
# async def prepare_start(body: PrepareStartRequest) -> Dict[str, Any]:
#     """Create run upload dirs under runs/{workflow_name}/{run_id}/upload/; return workflow_id for upload and start. (Legacy; prefer create-run.)"""
#     from autofabric.run_store import save_workflow_index
#     from autofabric.storage import get_storage

#     workflow_name = body.workflow_type
#     run_name = (body.run_name or "").strip() or _default_run_name(workflow_name)
#     slug = _slug(run_name)
#     workflow_id = f"fund-pkg-{slug}-{os.urandom(4).hex()}"
#     run_id = os.urandom(8).hex()
#     storage = get_storage()
#     storage.get_run_upload_dir(workflow_name, run_id, "input")
#     storage.get_run_upload_dir(workflow_name, run_id, "work")
#     save_workflow_index(workflow_id, workflow_name, run_id, upload_target="upload")
#     return {"workflow_id": workflow_id, "run_name": run_name}


def _first_upload_step_from_config(workflow_type: str) -> Optional[str]:
    """If workflow config has first step type 'upload', return that step id; else None."""
    try:
        config = _load_workflow_config(workflow_type)
        steps = config.get("steps") or []
        if steps and (steps[0].get("type") == "upload" or steps[0].get("id") == "upload"):
            return steps[0].get("id") or "upload"
    except FileNotFoundError:
        pass
    return None


@app.post("/workflows/create-run")
async def create_run(body: CreateRunRequest) -> Dict[str, Any]:
    """
    Create a new run: create run dirs under runs/{workflow_name}/{run_id}/, start workflow.
    Workflow waits at first step until user uploads and sends upload_complete signal.
    Returns workflow_id and run_id (Temporal run_id; use for detail page and step upload).
    """
    from autofabric.data import FundPackageInput
    from autofabric.run_store import save_workflow_index
    from autofabric.storage import get_storage
    from autofabric.workflows import FundPackageWorkflow

    try:
        config = _load_workflow_config(body.workflow_type)
        wf_type = config.get("workflow_type")
        if wf_type not in ("FundPackageWorkflow", "ConfigurableStepWorkflow"):
            raise HTTPException(
                status_code=400,
                detail=f"create-run supports FundPackageWorkflow or ConfigurableStepWorkflow (got {wf_type})",
            )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Workflow config not found: {body.workflow_type}.json")
    except HTTPException:
        raise

    workflow_name = body.workflow_type
    run_name = (body.run_name or "").strip() or _default_run_name(workflow_name)
    slug = _slug(run_name)
    storage_run_id = os.urandom(8).hex()
    storage = get_storage()

    try:
        storage.create_run_dir(
            workflow_definition_id=workflow_name,
            workflow_id=slug,
            run_id=storage_run_id,
            initial_parameters={},
            workflow_version="v1",
            trigger="manual",
        )
    except Exception:
        pass

    if wf_type == "ConfigurableStepWorkflow":
        from autofabric.run_store import save_workflow_index
        from autofabric.workflows import ConfigurableStepWorkflow

        params = dict(config.get("params") or {})
        # Optional: bind run dirs to params so steps can use ${params.input_dir} / ${params.output_dir}
        if config.get("compute") is not None:
            params["compute_config"] = config["compute"]
        input_step = config.get("create_run_input_step")  # e.g. "upload"
        output_step = config.get("create_run_output_step")  # e.g. "transaction_summary_compute"
        if input_step:
            input_dir = storage.get_step_artifact_dir(workflow_name, storage_run_id, input_step, "input")
            if input_dir:
                params["input_dir"] = input_dir
        if output_step:
            output_dir = storage.get_step_artifact_dir(workflow_name, storage_run_id, output_step, "output")
            if output_dir:
                params["output_dir"] = output_dir
        if input_step and not params.get("input_dir"):
            raise HTTPException(status_code=500, detail="Failed to resolve create_run_input_step dir for configurable workflow")
        workflow_id = f"cfg-{workflow_name}-{os.urandom(4).hex()}"
        inp = {
            "workflow_type": workflow_name,
            "params": params,
            "steps": config.get("steps") or [],
            "result": config.get("result"),
        }
        client = _get_client()
        handle = await client.start_workflow(
            ConfigurableStepWorkflow.run,
            inp,
            id=workflow_id,
            task_queue=_task_queue(),
        )
        run_id_raw = handle.result_run_id or handle.id
        temporal_run_id = _normalize_run_id(run_id_raw) or (str(run_id_raw) if run_id_raw else "")
        if temporal_run_id:
            try:
                _save_run_id_mapping(workflow_name, temporal_run_id, storage_run_id)
                save_workflow_index(workflow_id, workflow_name, storage_run_id, upload_target="first_step", workflow_id_business=slug)
            except Exception as e:
                logger.warning("create-run: failed to save run_mapping or workflow index: %s", e)
        return {
            "workflow_id": workflow_id,
            "run_id": temporal_run_id or str(run_id_raw) if run_id_raw else "",
            "run_name": run_name,
        }
    else:
        from autofabric.data import FundPackageInput
        from autofabric.run_store import save_workflow_index
        from autofabric.workflows import FundPackageWorkflow

        first_upload_step = "upload"
        input_dir = storage.get_step_artifact_dir(workflow_name, storage_run_id, first_upload_step, "input")
        work_dir = storage.get_run_dir(workflow_name, storage_run_id, "output")
        if not input_dir or not work_dir:
            raise HTTPException(status_code=500, detail="Failed to create run dirs")
        params = config.get("params") or {}
        zip_require_password = bool(params.get("zip_require_password", False))
        excel_sheet_indices = params.get("excel_sheet_indices")
        workflow_id = f"fund-pkg-{slug}-{os.urandom(4).hex()}"
        client = _get_client()
        inp = FundPackageInput(
            input_dir=input_dir,
            work_dir=work_dir,
            expected_file_count=4,
            fund_name_cell="B3",
            zip_path=None,
            zip_require_password=zip_require_password,
            excel_sheet_indices=excel_sheet_indices if isinstance(excel_sheet_indices, list) else None,
        )
        handle = await client.start_workflow(
            FundPackageWorkflow.run,
            inp,
            id=workflow_id,
            task_queue=_task_queue(),
        )
        run_id_raw = handle.result_run_id or handle.id
        temporal_run_id = _normalize_run_id(run_id_raw) or (str(run_id_raw) if run_id_raw else "")
        if temporal_run_id:
            try:
                _save_run_id_mapping(workflow_name, temporal_run_id, storage_run_id)
                save_workflow_index(workflow_id, workflow_name, storage_run_id, upload_target="first_step", workflow_id_business=slug)
            except Exception as e:
                logger.warning("create-run: failed to save run_mapping or workflow index (list/upload may not find run): %s", e)
        return {
            "workflow_id": workflow_id,
            "run_id": temporal_run_id or str(run_id_raw) if run_id_raw else "",
            "run_name": run_name,
        }


def _save_run_id_mapping(workflow_name: str, temporal_run_id: str, storage_run_id: str) -> None:
    """Persist temporal_run_id -> storage_run_id under workflows/{workflow_name}/run_mapping.json."""
    from autofabric.run_store import RUN_MAPPING_FILE
    from autofabric.storage import get_storage

    storage = get_storage()
    raw = storage.read_workflow_file(workflow_name, RUN_MAPPING_FILE)
    data = json.loads(raw.decode("utf-8")) if raw else {}
    data.setdefault("run_ids", {})[temporal_run_id] = storage_run_id
    storage.write_workflow_file(workflow_name, RUN_MAPPING_FILE, json.dumps(data, indent=2).encode("utf-8"))


@app.post("/workflows/start")
async def start_workflow(body: FundPackageStartRequest) -> Dict[str, Any]:
    """Start FundPackageWorkflow. If workflow_id is set: copy run upload to first step input, use runs/{workflow_name}/{run_id}/."""
    from autofabric.data import FundPackageInput
    from autofabric.run_store import resolve_workflow_name_and_run_id, save_workflow_index
    from autofabric.storage import get_storage
    from autofabric.workflows import FundPackageWorkflow

    if body.workflow_id:
        storage = get_storage()
        workflow_id = body.workflow_id
        workflow_name, run_id = resolve_workflow_name_and_run_id(workflow_id)
        if not workflow_name or not run_id:
            raise HTTPException(status_code=400, detail="Unknown workflow_id; call prepare-start first.")
        input_dir = storage.copy_staging_to_first_step_input(workflow_name, run_id, "list_excel_files")
        work_dir = storage.get_run_dir(workflow_name, run_id, "output")
        if not input_dir or not work_dir:
            raise HTTPException(status_code=400, detail="Run dirs not ready; call prepare-start first.")
    else:
        input_dir = body.input_dir
        work_dir = body.work_dir
        if not input_dir or not work_dir:
            raise HTTPException(status_code=400, detail="input_dir and work_dir required when workflow_id not provided.")
        workflow_id = f"fund-pkg-{os.urandom(4).hex()}"

    client = _get_client()
    inp = FundPackageInput(
        input_dir=input_dir,
        work_dir=work_dir,
        expected_file_count=body.expected_file_count,
        fund_name_cell=body.fund_name_cell,
        zip_path=body.zip_path,
    )
    handle = await client.start_workflow(
        FundPackageWorkflow.run,
        inp,
        id=workflow_id,
        task_queue=_task_queue(),
    )
    run_id_raw = handle.result_run_id or handle.id
    temporal_run_id = _normalize_run_id(run_id_raw) if run_id_raw else (str(run_id_raw) if run_id_raw else "")
    if body.workflow_id and temporal_run_id:
        try:
            workflow_name, run_id = resolve_workflow_name_and_run_id(workflow_id)
            if workflow_name and run_id:
                _save_run_id_mapping(workflow_name, temporal_run_id, run_id)
                save_workflow_index(workflow_id, workflow_name, run_id, upload_target="upload")
        except Exception:
            pass
    return {"workflow_id": handle.id, "run_id": temporal_run_id or str(run_id_raw) if run_id_raw else ""}


@app.post("/workflows/start-by-config")
async def start_workflow_by_config(body: StartByConfigRequest) -> Dict[str, Any]:
    """Start a config-driven workflow. workflow_type = config name (e.g. fund_package). No new code per workflow."""
    from autofabric.workflows import ConfigurableStepWorkflow

    try:
        config = _load_workflow_config(body.workflow_type)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Config not found: {body.workflow_type}.json")

    steps = config.get("steps")
    if not steps:
        raise HTTPException(status_code=400, detail="Config has no steps")

    params = {**(config.get("params") or {}), **(body.params or {})}
    result_tpl = config.get("result")
    inp = {
        "workflow_type": body.workflow_type,
        "params": params,
        "steps": steps,
        "result": result_tpl,
    }

    client = _get_client()
    workflow_id = f"cfg-{body.workflow_type}-{os.urandom(4).hex()}"
    handle = await client.start_workflow(
        ConfigurableStepWorkflow.run,
        inp,
        id=workflow_id,
        task_queue=_task_queue(),
    )
    run_id = handle.result_run_id or handle.id
    try:
        from autofabric.run_store import save_workflow_index
        save_workflow_index(workflow_id, body.workflow_type, str(run_id), upload_target="first_step")
    except Exception:
        pass
    return {"workflow_id": handle.id, "run_id": str(run_id)}


@app.post("/workflows/replay-from-step")
async def start_workflow_from_step(body: StartFromStepRequest) -> Dict[str, Any]:
    """
    Start a new workflow run from a given step index, using a COMPLETED run's params and step outputs.
    The new run will skip steps 0..step_index-1 and use their outputs from the source run.
    """
    from autofabric.data import FundPackageInput
    from autofabric.workflows import FundPackageWorkflow

    data = await get_workflow(body.source_workflow_id)
    # status = (data.get("status") or "").replace("WorkflowExecutionStatus.", "")
    status = normalize_workflow_status(data.get("status") or "")
    if status != "COMPLETED":
        raise HTTPException(
            status_code=400,
            detail=f"Source workflow must be COMPLETED (current: {status})",
        )

    steps = data.get("steps") or []
    # Exclude approval and upload (upload has no activity output); rest are the 5 activity steps
    activity_steps = [
        s for s in steps
        if s.get("step_id") not in ("approval", "upload") and s.get("name") != "待用户批准"
    ]
    # step_index from client is index in full 6-step list (upload + 5 activities), so 0..5
    step_index = max(0, min(body.step_index, 5))
    if step_index >= 6:
        raise HTTPException(
            status_code=400,
            detail="step_index must be in [0, 5]",
        )

    wf_id = body.source_workflow_id
    if (wf_id or "").startswith("cfg-"):
        raise HTTPException(
            status_code=501,
            detail="start-from-step for config-driven (cfg-*) workflows not implemented yet",
        )

    # FundPackageWorkflow: step_ids include "upload"; activity_steps are 5 (no upload in history)
    step_ids = ["upload", "list_excel_files", "read_excel_cell_b3", "rename_files_by_fund_name", "excel_to_pdf", "zip_folder"]
    initial_outputs: Dict[str, Any] = {}
    for i in range(1, step_index):  # skip 0 (upload has no output)
        if i - 1 < len(activity_steps) and i < len(step_ids):
            out = activity_steps[i - 1].get("output")
            if out is not None:
                initial_outputs[step_ids[i]] = out

    first_input = (activity_steps[0].get("input") or {}) if activity_steps else {}
    result = data.get("result") or {}
    input_dir = first_input.get("directory") or first_input.get("source_dir") or first_input.get("input_dir") or "./input"
    work_dir = result.get("work_dir")
    if not work_dir:
        for s in activity_steps:
            inp = s.get("input") or {}
            work_dir = inp.get("target_dir") or inp.get("output_dir") or work_dir
            if work_dir:
                break
    work_dir = work_dir or first_input.get("target_dir") or first_input.get("work_dir") or "./work"
    expected = 4
    fund_name_cell = "B3"
    for s in activity_steps:
        inp = s.get("input") or {}
        if "expected_count" in inp:
            expected = int(inp["expected_count"]) if inp["expected_count"] is not None else 4
        if inp.get("cell"):
            fund_name_cell = str(inp["cell"])

    zip_require_password = False
    try:
        cfg = _load_workflow_config("fund_package")
        p = cfg.get("params") or {}
        zip_require_password = bool(p.get("zip_require_password", False))
        excel_sheet_indices = p.get("excel_sheet_indices")
        excel_sheet_indices = excel_sheet_indices if isinstance(excel_sheet_indices, list) else None
    except Exception:
        zip_require_password = False
        excel_sheet_indices = None

    inp = FundPackageInput(
        input_dir=input_dir,
        work_dir=work_dir,
        expected_file_count=expected,
        fund_name_cell=fund_name_cell,
        zip_path=None,
        zip_require_password=zip_require_password,
        excel_sheet_indices=excel_sheet_indices,
        start_from_step=step_index,
        initial_step_outputs=initial_step_outputs if step_index > 0 else None,
    )
    client = _get_client()
    handle = await client.start_workflow(
        FundPackageWorkflow.run,
        inp,
        id=f"fund-pkg-{os.urandom(4).hex()}",
        task_queue=_task_queue(),
    )
    # So get_workflow can show full steps even when workflow_state query times out (worker not ready yet)
    _replay_context_store[handle.id] = {
        "initial_start_index": step_index,
        "initial_step_outputs": initial_outputs,
        "rollback_step_ids": step_ids,
    }
    return {
        "workflow_id": handle.id,
        "run_id": handle.result_run_id or handle.id,
        "from_step_index": step_index,
        "source_workflow_id": wf_id,
    }


@app.get("/workflows")
async def list_workflows() -> Dict[str, Any]:
    """List workflow executions (FundPackageWorkflow + ConfigurableStepWorkflow)."""
    client = _get_client()
    workflows: List[Dict[str, Any]] = []
    for query in ('WorkflowType="FundPackageWorkflow"', 'WorkflowType="ConfigurableStepWorkflow"'):
        try:
            async for wf in client.list_workflows(query=query):
                wf_id = getattr(wf, "workflow_id", None) or getattr(wf, "id", str(wf))
                run_id = getattr(wf, "run_id", None) or ""
                status = getattr(wf, "status", None) or getattr(wf, "close_status", "UNKNOWN")
                start_time = getattr(wf, "start_time", None)
                close_time = getattr(wf, "close_time", None)
                workflow_type = _workflow_type_from_id(wf_id)
                workflows.append({
                    "workflow_id": wf_id,
                    "run_id": run_id,
                    "workflow_type": workflow_type,
                    "status": str(status) if status else "UNKNOWN",
                    "start_time": start_time.isoformat() if start_time else None,
                    "close_time": close_time.isoformat() if close_time else None,
                })
        except Exception:
            continue
    workflows.sort(key=lambda w: w.get("start_time") or "", reverse=True)
    return {"workflows": workflows}


@app.post("/workflows/cleanup")
async def cleanup_workflows(body: Optional[CleanupRequest] = Body(default=None)) -> Dict[str, Any]:
    """Remove old workflow instances. keep=2 (default) keeps last 2 completed; keep=0 deletes all completed (and optionally running if delete_running=True)."""
    opts = body or CleanupRequest()
    client = _get_client()
    from temporalio.api.common.v1 import message_pb2 as common_pb
    from temporalio.api.workflowservice.v1 import request_response_pb2 as wf_req

    keep = max(0, opts.keep)
    all_completed: List[Dict[str, Any]] = []
    running_list: List[Dict[str, Any]] = []
    for query in ('WorkflowType="FundPackageWorkflow"', 'WorkflowType="ConfigurableStepWorkflow"'):
        try:
            async for wf in client.list_workflows(query=query):
                status = getattr(wf, "status", None) or getattr(wf, "close_status", None)
                status_str = str(status) if status else ""
                wf_id = getattr(wf, "workflow_id", None) or getattr(wf, "id", str(wf))
                run_id = getattr(wf, "run_id", None) or ""
                close_time = getattr(wf, "close_time", None)
                if "COMPLETED" in status_str.upper() or "FAILED" in status_str.upper():
                    all_completed.append({"workflow_id": wf_id, "run_id": run_id, "close_time": close_time})
                elif "RUNNING" in status_str.upper() or "CONTINUED" in status_str.upper():
                    running_list.append({"workflow_id": wf_id, "run_id": run_id})
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"List workflows failed: {e}")

    # Sort by close_time descending (most recent first); None last
    all_completed.sort(key=lambda x: (x["close_time"] is None, -(x["close_time"].timestamp() if x["close_time"] else 0)))
    to_delete = all_completed[keep:] if keep > 0 else all_completed
    deleted = []
    for item in to_delete:
        try:
            req = wf_req.DeleteWorkflowExecutionRequest(
                namespace=client.namespace,
                workflow_execution=common_pb.WorkflowExecution(
                    workflow_id=item["workflow_id"],
                    run_id=item["run_id"],
                ),
            )
            await client.workflow_service.delete_workflow_execution(req)
            deleted.append(item["workflow_id"])
        except Exception as e:
            deleted.append({"workflow_id": item["workflow_id"], "error": str(e)})

    if keep == 0 and opts.delete_running and running_list:
        for item in running_list:
            try:
                handle = client.get_workflow_handle(item["workflow_id"], run_id=item["run_id"])
                await handle.terminate()
                deleted.append(item["workflow_id"])
            except Exception as e:
                deleted.append({"workflow_id": item["workflow_id"], "error": str(e)})

    # Clear in-memory caches for deleted workflow ids
    for wf_id in deleted:
        if isinstance(wf_id, str):
            _step_io_store.pop(wf_id, None)
            _replay_context_store.pop(wf_id, None)

    return {
        "kept": keep,
        "deleted_count": len(deleted),
        "deleted": deleted,
    }


@app.post("/workflows/{workflow_id}/steps/io")
async def record_step_io(workflow_id: str, body: StepIORecord) -> Dict[str, str]:
    """Record activity input/output for a step (called by worker). Enables detail page to show I/O."""
    if workflow_id not in _step_io_store:
        _step_io_store[workflow_id] = {}
    _step_io_store[workflow_id][body.activity_id] = {
        "input": body.input,
        "output": body.output,
    }
    return {"ok": "recorded", "workflow_id": workflow_id, "activity_id": body.activity_id}


@app.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str) -> Dict[str, Any]:
    """Get workflow run detail: status, result (if completed), steps (from history)."""
    from autofabric.workflows import FundPackageWorkflow

    if not (workflow_id or "").strip():
        raise HTTPException(status_code=400, detail="workflow_id is required")
    try:
        client = _get_client()
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("get_workflow client failed: %s", e)
        raise HTTPException(status_code=503, detail=str(e))
    try:
        handle = client.get_workflow_handle(workflow_id)
        desc = await handle.describe()
    except Exception as e:
        logger.exception("get_workflow describe failed workflow_id=%s: %s", workflow_id, e)
        raise HTTPException(status_code=502, detail=f"无法获取流程状态: {e}")
    status_raw = str(desc.status) if hasattr(desc, "status") else "UNKNOWN"
    # status_str = status_raw.replace("WorkflowExecutionStatus.", "")
    status_str = normalize_workflow_status(status_raw)

    start_time = getattr(desc, "start_time", None)
    close_time = getattr(desc, "close_time", None)
    result = None
    if status_str == "COMPLETED":
        try:
            result = await handle.result()
        except Exception as e:
            result = {"error": str(e)}
    elif status_str == "FAILED":
        try:
            await handle.result()
        except Exception as e:
            result = {"error": str(e)}

    run_id = _normalize_run_id(getattr(desc, "run_id", None)) or ""
    # When workflow completed, sync run upload to run dirs and update run_metadata in store
    if status_str in ("COMPLETED", "FAILED") and workflow_id and run_id and (workflow_id or "").startswith("fund-pkg-"):
        try:
            from autofabric.run_store import resolve_run_id_for_storage, resolve_workflow_name, resolve_workflow_run_triple
            from autofabric.storage import get_storage
            storage = get_storage()
            workflow_name = resolve_workflow_name(workflow_id)
            if workflow_name:
                storage_run_id = resolve_run_id_for_storage(workflow_name, run_id)
                if status_str == "COMPLETED" and not (workflow_id or "").startswith("fund-pkg-"):
                    # fund-pkg uses steps/01_upload/input only; skip legacy copy_upload_to_run to avoid creating upload/, input/
                    storage.copy_upload_to_run(workflow_name, storage_run_id)
                def_id, wf_business, _ = resolve_workflow_run_triple(workflow_id)
                if def_id and wf_business:
                    end_val = close_time.isoformat() if close_time and hasattr(close_time, "isoformat") else None
                    storage.update_run_metadata(def_id, wf_business, storage_run_id, {
                        "status": "completed" if status_str == "COMPLETED" else "failed",
                        "end_time": end_val,
                    })
        except Exception:
            pass
    events: List[Any] = []
    try:
        async for ev in handle.fetch_history_events():
            events.append(ev)
    except Exception as e:
        logger.exception("get_workflow fetch_history_events failed workflow_id=%s: %s", workflow_id, e)
        raise HTTPException(status_code=502, detail=f"获取历史记录失败: {e}")
    steps = _parse_history_to_steps(events, workflow_id=workflow_id, run_id=run_id)

    # When running: query workflow_state (includes waiting_for so framework can render tool UI via hook)
    workflow_state: Optional[Dict[str, Any]] = None
    review_history: List[Dict[str, Any]] = []
    if status_str in ("RUNNING", "CONTINUED_AS_NEW"):
        wf_cls = _workflow_signal_class(workflow_id)
        query_timeout = 12.0
        for attempt in range(3):
            try:
                workflow_state = await asyncio.wait_for(
                    handle.query(wf_cls.workflow_state),
                    timeout=query_timeout,
                )
                if workflow_state:
                    review_history = workflow_state.get("review_history") or []
                break
            except (asyncio.TimeoutError, Exception):
                workflow_state = None
                if attempt < 2:
                    await asyncio.sleep(1.0)
                else:
                    logger.warning("workflow_state query failed after %s attempts workflow_id=%s", 3, workflow_id)

    # Fund-pkg: first step is "upload" (no activity in history); prepend so UI shows 6 steps
    fund_pkg_step_ids = ["upload", "list_excel_files", "read_excel_cell_b3", "rename_files_by_fund_name", "excel_to_pdf", "zip_folder"]
    if (workflow_id or "").startswith("fund-pkg-"):
        upload_done = len(steps) > 0  # at least one activity ran => user already sent upload_complete
        upload_step = {
            "step_id": "upload",
            "activity_id": "",
            "name": "上传文件",
            "input": None,
            "output": None,
            "status": "COMPLETED" if upload_done else "RUNNING",
        }
        steps = [upload_step] + steps
        # Normalize step_id to activity name so frontend can detect zip_folder etc.
        for s in steps:
            name = s.get("name") or s.get("activity_id")
            if name and name in fund_pkg_step_ids:
                s["step_id"] = name
        # For RUNNING steps, try stored I/O by step_id (e.g. zip_folder) so we show COMPLETED once activity wrote output
        if workflow_id and run_id:
            try:
                from autofabric.run_store import read_step_io
                for s in steps:
                    if s.get("status") != "RUNNING" or s.get("step_id") not in fund_pkg_step_ids:
                        continue
                    stored = read_step_io(workflow_id, run_id, s["step_id"])
                    if stored and stored.get("output") is not None:
                        if s.get("output") is None:
                            s["output"] = stored["output"]
                        s["status"] = "COMPLETED"
            except Exception:
                pass

    # Replay-from-step: workflow skipped steps 0..initial_start_index-1; prepend them so UI shows full list
    # Use workflow_state from query if available; else use in-memory store (for new run before worker picks up)
    replay_ctx = workflow_state or _replay_context_store.get(workflow_id)
    if replay_ctx:
        initial_start = replay_ctx.get("initial_start_index") or 0
        rollback_ids = replay_ctx.get("rollback_step_ids") or []
        initial_outputs = replay_ctx.get("initial_step_outputs") or {}
        if initial_start > 0 and rollback_ids:
            prefix: List[Dict[str, Any]] = []
            for i in range(initial_start):
                if i >= len(rollback_ids):
                    break
                step_id = rollback_ids[i]
                prefix.append({
                    "step_id": step_id,
                    "activity_id": "",
                    "name": step_id,
                    "input": None,
                    "output": initial_outputs.get(step_id),
                    "status": "COMPLETED",
                })
            # Normalize history steps: use activity name as step_id when in rollback_ids so order matches
            for s in steps:
                name = s.get("name") or s.get("activity_id")
                if name and name in rollback_ids:
                    s["step_id"] = name
            steps = prefix + steps
        # Once we got workflow_state from query, no need to keep replay context for this run
        if workflow_state and workflow_id in _replay_context_store:
            _replay_context_store.pop(workflow_id, None)

    # Fund-pkg：始终包含「待用户批准」步骤，便于前端展示操作区；未到审核时为 PENDING，到达后为 RUNNING
    if (workflow_id or "").startswith("fund-pkg-"):
        has_approval = any(s.get("step_id") == "approval" for s in steps)
        if not has_approval:
            steps.append({
                "step_id": "approval",
                "activity_id": "",
                "name": "待用户批准",
                "input": {"workflow_id": workflow_id, "message": "请审核压缩包内容后点击通过或拒绝"},
                "output": None,
                "status": "PENDING",
            })

    # 当 5 个活动步骤均完成且未在回退中时，将批准步骤状态设为 RUNNING（流程在等审核）
    if status_str in ("RUNNING", "CONTINUED_AS_NEW") and steps:
        phase = (workflow_state or {}).get("phase") if workflow_state else None
        if phase != "waiting_fix":
            activity_steps_only = [s for s in steps if s.get("name") != "上传文件" and (s.get("activity_id") or s.get("name"))]
            completed_activities = sum(1 for s in activity_steps_only if s.get("status") == "COMPLETED")
            if len(activity_steps_only) >= 5 and completed_activities >= 5:
                for s in steps:
                    if s.get("step_id") == "approval":
                        s["status"] = "RUNNING"
                        break
    elif result and isinstance(result, dict):
        review_history = result.get("review_history") or []
        # 流程已结束（通过/拒绝）：将 approval 步骤标为 COMPLETED，前端才能从 PENDING/RUNNING 更新
        for s in steps:
            if s.get("step_id") == "approval":
                s["status"] = "COMPLETED"
                if s.get("output") is None and (result.get("rejected") is not None or result.get("ok") is not None):
                    s["output"] = {"approved": not result.get("rejected", True), "result": result}
                break

    # waiting_for: only from workflow query (step's own state). Do not derive from other steps; hook renders UI from this only.
    waiting_for = (workflow_state or {}).get("waiting_for")
    waiting_zip_password = (waiting_for or {}).get("tool_ui") == "zip_password"

    zip_require_password_config = False
    if (workflow_id or "").startswith("fund-pkg-"):
        try:
            config = _load_workflow_config("fund_package")
            zip_require_password_config = bool((config.get("params") or {}).get("zip_require_password", False))
        except Exception:
            pass

    workflow_type = _workflow_type_from_id(workflow_id)
    out: Dict[str, Any] = {
        "workflow_id": workflow_id,
        "workflow_type": workflow_type,
        "run_id": run_id,
        "status": status_str,
        "start_time": start_time.isoformat() if start_time else None,
        "close_time": close_time.isoformat() if close_time else None,
        "result": result,
        "steps": steps,
        "review_history": review_history,
        "waiting_for": waiting_for,
        "waiting_zip_password": waiting_zip_password,
        "zip_require_password": zip_require_password_config,
    }
    if workflow_state:
        out["workflow_state"] = workflow_state
    return out


@app.get("/workflows/{workflow_id}/export")
async def export_workflow_steps(workflow_id: str):
    """Export workflow detail (steps with input/output, result) as JSON file download."""
    from fastapi.responses import JSONResponse
    data = await get_workflow(workflow_id)
    return JSONResponse(
        content={
            "workflow_id": data["workflow_id"],
            "run_id": data.get("run_id"),
            "status": data.get("status"),
            "result": data.get("result"),
            "steps": data.get("steps", []),
        },
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="workflow-{workflow_id}-steps.json"',
        },
    )


def _collect_artifact_paths_from_steps(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract file paths from step outputs for artifact list. Mark exists so UI can show 已不存在."""
    out: List[Dict[str, Any]] = []
    for step in steps or []:
        output = step.get("output")
        if not isinstance(output, dict):
            continue
        files: List[Dict[str, Any]] = []
        seen_paths: set = set()

        def add_file(p: str, typ: str) -> None:
            if not isinstance(p, str) or p in seen_paths:
                return
            seen_paths.add(p)
            try:
                resolved = Path(p).resolve()
                exists = resolved.is_file()
            except (OSError, RuntimeError):
                exists = False
            files.append({"path": p, "name": Path(p).name, "type": typ, "exists": exists})

        if output.get("zip_file"):
            add_file(output["zip_file"], "zip")
        for key in ("pdf_file", "file"):
            rows = output.get("rows")
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and row.get(key):
                    add_file(row[key], "file")
        if files:
            out.append({"step_name": step.get("name", ""), "step_id": step.get("step_id"), "files": files})
    return out


@app.get("/workflows/{workflow_id}/artifacts")
async def list_workflow_artifacts(workflow_id: str) -> Dict[str, Any]:
    """List artifact files from step outputs (PDFs, zip, etc.) for this workflow."""
    data = await get_workflow(workflow_id)
    steps = data.get("steps", [])
    artifacts = _collect_artifact_paths_from_steps(steps)
    work_dir = None
    if isinstance(data.get("result"), dict):
        work_dir = data["result"].get("work_dir")
    return {"workflow_id": workflow_id, "artifacts": artifacts, "work_dir": work_dir}


def _safe_upload_filename(name: str) -> str:
    """Keep filename safe; avoid path traversal."""
    if not name or name.strip() == "":
        return "upload"
    base = Path(name).name
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in base) or "upload"


# @app.post("/workflows/{workflow_id}/upload")
# async def upload_workflow_staging(workflow_id: str, file: UploadFile = File(...)) -> Dict[str, Any]:
#     """Upload a file: create-run uses first step input dir; prepare-start uses run upload/input."""
#     from autofabric.run_store import resolve_upload_target, resolve_workflow_name_and_run_id
#     from autofabric.storage import get_storage

#     workflow_name, run_id = resolve_workflow_name_and_run_id(workflow_id)
#     if not workflow_name or not run_id:
#         raise HTTPException(status_code=400, detail="Unknown workflow_id; call create-run or prepare-start first.")
#     storage = get_storage()
#     target = resolve_upload_target(workflow_id)
#     if target == "upload":
#         staging_dir = storage.get_run_upload_dir(workflow_name, run_id, "input")
#     else:
#         first_upload_step = _first_upload_step_from_config(workflow_name) or "upload"
#         staging_dir = storage.get_step_artifact_dir(workflow_name, run_id, first_upload_step, "input")
#     if not staging_dir:
#         raise HTTPException(status_code=400, detail="Upload dir not available.")
#     filename = _safe_upload_filename(file.filename or "upload")
#     path = Path(staging_dir) / filename
#     try:
#         content = await file.read()
#         path.write_bytes(content)
#     except OSError as e:
#         raise HTTPException(status_code=500, detail=str(e))
#     return {"workflow_id": workflow_id, "filename": filename, "path": str(path)}


def _step_logs_dir(workflow_id: str, run_id: str, step_id: str) -> Optional[Path]:
    """Return Path to steps/<step_id>/logs (resolve step_id via storage so 01_upload etc. work)."""
    from autofabric.storage import get_storage
    workflow_name, storage_run_id = _storage_run_id(workflow_id, run_id)
    storage = get_storage()
    inp_dir = storage.get_step_artifact_dir(workflow_name, storage_run_id, step_id, "input")
    if inp_dir:
        return Path(inp_dir).parent / "logs"
    return None


def _storage_run_id(workflow_id: str, run_id: str) -> tuple:
    """Resolve (workflow_name, storage_run_id) for step file ops. Prefer index, then run_mapping with inferred workflow_name. Never raises."""
    try:
        from autofabric.run_store import resolve_run_id_for_storage, resolve_workflow_name, resolve_workflow_name_and_run_id
        wf_id = workflow_id or ""
        run_id_n = _normalize_run_id(run_id) or (run_id or "")
        # 1) Prefer index (create-run writes workflow_id -> workflow_name, storage_run_id)
        index_name, index_run_id = resolve_workflow_name_and_run_id(wf_id)
        if index_name and index_run_id:
            return index_name, index_run_id
        # 2) Fallback: fund-pkg run_mapping is under workflows/fund_package/, so infer workflow_name
        workflow_name = resolve_workflow_name(wf_id)
        if not workflow_name and (wf_id or "").startswith("fund-pkg-"):
            workflow_name = "fund_package"
        if not workflow_name:
            workflow_name = wf_id or "unknown"
        storage_run_id = resolve_run_id_for_storage(workflow_name, run_id_n)
        return workflow_name, storage_run_id
    except Exception as e:
        logger.warning("_storage_run_id failed workflow_id=%s run_id=%s: %s", workflow_id, run_id, e)
        return (workflow_id or "unknown", run_id or "")


@app.get("/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/files")
async def list_step_files(workflow_id: str, run_id: str, step_id: str) -> Dict[str, Any]:
    """List files in this step's input/ and output/ dirs (for detail panel)."""
    try:
        from autofabric.storage import get_storage
        workflow_name, storage_run_id = _storage_run_id(workflow_id or "", run_id or "")
        storage = get_storage()
        if not storage:
            raise HTTPException(status_code=503, detail="Storage not available")
        files = storage.list_step_artifact_files(workflow_name, storage_run_id, step_id or "")
        if step_id and step_id.lower() == "upload" and not (files.get("input") or []):
            logger.warning(
                "list_step_files upload empty: workflow_id=%s run_id=%s -> workflow_name=%s storage_run_id=%s (check index and run_mapping)",
                workflow_id, run_id, workflow_name, storage_run_id,
            )
        return {"workflow_id": workflow_id, "run_id": run_id, "step_id": step_id, "input": files.get("input") or [], "output": files.get("output") or []}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("list_step_files failed: workflow_id=%s run_id=%s step_id=%s", workflow_id, run_id, step_id)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/logs")
async def list_step_logs(workflow_id: str, run_id: str, step_id: str) -> Dict[str, Any]:
    """List log file names for this step (e.g. run.log). Engine writes via context.logger -> store.append_step_log."""
    try:
        logs_dir = _step_logs_dir(workflow_id or "", run_id or "", step_id or "")
        if not logs_dir or not logs_dir.is_dir():
            return {"workflow_id": workflow_id, "run_id": run_id, "step_id": step_id, "logs": []}
        logs = [{"name": p.name} for p in sorted(logs_dir.iterdir()) if p.is_file()]
        return {"workflow_id": workflow_id, "run_id": run_id, "step_id": step_id, "logs": logs}
    except Exception as e:
        logger.warning("list_step_logs failed: workflow_id=%s run_id=%s step_id=%s: %s", workflow_id, run_id, step_id, e)
        return {"workflow_id": workflow_id, "run_id": run_id, "step_id": step_id, "logs": []}


@app.get("/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/logs/{name}")
async def serve_step_log(workflow_id: str, run_id: str, step_id: str, name: str):
    """Serve a step log file as text (e.g. run.log)."""
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    logs_dir = _step_logs_dir(workflow_id, run_id, step_id)
    if not logs_dir or not logs_dir.is_dir():
        raise HTTPException(status_code=404, detail="Step logs not found")
    path = (logs_dir / name).resolve()
    try:
        path.relative_to(logs_dir.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Path not allowed")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(path.read_text(encoding="utf-8", errors="replace"))


@app.get("/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/file")
async def serve_step_file(
    workflow_id: str, run_id: str, step_id: str,
    subdir: str, name: str,
):
    """Serve a file from step's input or output dir. subdir=input|output, name=filename."""
    from fastapi.responses import FileResponse
    from autofabric.storage import get_storage
    if subdir not in ("input", "output"):
        raise HTTPException(status_code=400, detail="subdir must be input or output")
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    workflow_name, storage_run_id = _storage_run_id(workflow_id, run_id)
    storage = get_storage()
    dir_path = storage.get_step_artifact_dir(workflow_name, storage_run_id, step_id, subdir)
    if not dir_path:
        raise HTTPException(status_code=404, detail="Step dir not found")
    base = Path(dir_path).resolve()
    path = (base / name).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=403, detail="Path not allowed")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=path.name)


@app.post("/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/upload")
async def upload_step_file(
    workflow_id: str, run_id: str, step_id: str,
    file: UploadFile = File(...),
    subdir: str = "input",
) -> Dict[str, Any]:
    """Upload a file to a step's input or output dir. subdir: input (default) or output."""
    from autofabric.storage import get_storage
    if subdir not in ("input", "output"):
        raise HTTPException(status_code=400, detail="subdir must be input or output")
    workflow_name, storage_run_id = _storage_run_id(workflow_id, run_id)
    storage = get_storage()
    step_dir_path = storage.get_step_artifact_dir(workflow_name, storage_run_id, step_id, subdir)
    if not step_dir_path:
        raise HTTPException(status_code=400, detail="Step artifact dir not available")
    filename = _safe_upload_filename(file.filename or "upload")
    path = Path(step_dir_path) / filename
    try:
        content = await file.read()
        path.write_bytes(content)
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"workflow_id": workflow_id, "run_id": run_id, "step_id": step_id, "subdir": subdir, "filename": filename}


@app.get("/workflows/{workflow_id}/file")
async def serve_workflow_file(workflow_id: str, path: str):
    """Serve a file that appears in this workflow's step outputs. path = absolute path (URL-encoded)."""
    from fastapi.responses import FileResponse
    import urllib.parse
    base = Path(os.environ.get("AUTOFABRIC_BASE", _CONFIG_DIR.parent)).resolve()
    try:
        resolved = Path(urllib.parse.unquote(path)).resolve()
        resolved.relative_to(base)
    except (ValueError, OSError):
        raise HTTPException(status_code=403, detail="Path not allowed")
    data = await get_workflow(workflow_id)
    allowed_paths = set()
    for step in data.get("steps", []) or []:
        output = step.get("output")
        if not isinstance(output, dict):
            continue
        if output.get("zip_file") and isinstance(output["zip_file"], str):
            allowed_paths.add(Path(output["zip_file"]).resolve())
        for row in output.get("rows") or []:
            if not isinstance(row, dict):
                continue
            for k in ("pdf_file", "file"):
                if row.get(k) and isinstance(row[k], str):
                    allowed_paths.add(Path(row[k]).resolve())
    if resolved not in allowed_paths:
        raise HTTPException(status_code=404, detail="File not in workflow artifacts")
    if not resolved.is_file():
        raise HTTPException(
            status_code=404,
            detail="文件不存在（可能已被后续步骤重命名或删除，如 list_excel_files 中的文件在 rename 后已移动）",
        )
    media = "application/pdf" if resolved.suffix.lower() == ".pdf" else None
    return FileResponse(resolved, filename=resolved.name, media_type=media)


@app.get("/workflows/{workflow_id}/download")
async def download_workflow_artifact(workflow_id: str):
    """Download the zip artifact from workflow result (if completed and zip_file exists)."""
    from fastapi.responses import FileResponse
    client = _get_client()
    handle = client.get_workflow_handle(workflow_id)
    desc = await handle.describe()
    if str(desc.status) != "COMPLETED":
        raise HTTPException(status_code=400, detail="Workflow not completed")
    try:
        result = await handle.result()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    zip_path = result.get("zip_file") if isinstance(result, dict) else None
    if not zip_path:
        raise HTTPException(status_code=404, detail="No zip_file in result")
    path = Path(zip_path)
    base = Path(os.environ.get("AUTOFABRIC_BASE", _CONFIG_DIR.parent)).resolve()
    try:
        path = path.resolve()
        path.relative_to(base)
    except (ValueError, OSError):
        raise HTTPException(status_code=403, detail="Path not under allowed base")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/zip",
    )


def _workflow_signal_class(workflow_id: str):
    """Use ConfigurableStepWorkflow for config-driven runs (id starts with cfg-)."""
    from autofabric.workflows import ConfigurableStepWorkflow, FundPackageWorkflow
    return ConfigurableStepWorkflow if (workflow_id or "").startswith("cfg-") else FundPackageWorkflow


def _workflow_type_from_id(workflow_id: str) -> Optional[str]:
    """Infer workflow_type for API (e.g. fund_package). Used so frontend can load config for rollback/approval."""
    if not workflow_id:
        return None
    if workflow_id.startswith("cfg-"):
        parts = workflow_id.split("-", 2)
        return parts[1] if len(parts) > 2 else None
    if workflow_id.startswith("fund-pkg-"):
        return "fund_package"
    try:
        from autofabric.run_store import resolve_workflow_name
        return resolve_workflow_name(workflow_id)
    except Exception:
        return None


def _normalize_run_id(rid: Any) -> Optional[str]:
    """Convert run_id from describe() to string for API and handle. Always return 32-char hex so mapping lookup works."""
    if rid is None:
        return None
    if hasattr(rid, "hex"):
        return rid.hex()
    s = str(rid).strip() if rid else ""
    if not s:
        return None
    # UUID string with dashes (e.g. from Temporal) -> 32-char hex so it matches create-run mapping
    if len(s) == 36 and s.count("-") == 4:
        try:
            import uuid
            return uuid.UUID(s).hex
        except (ValueError, TypeError):
            pass
    return s


@app.post("/workflows/{workflow_id}/signal/review")
async def signal_review(workflow_id: str, body: ReviewSignalRequest) -> Dict[str, Any]:
    """Send review_result signal (approve/reject, optional resume_from_step and comments)."""
    client = _get_client()
    run_id = (body.run_id or "").strip() or None
    if not run_id:
        h = client.get_workflow_handle(workflow_id)
        desc = await h.describe()
        run_id = _normalize_run_id(getattr(desc, "run_id", None))
    handle = client.get_workflow_handle(workflow_id, run_id=run_id)
    # Use signal name string so we don't depend on workflow class (same name for all workflow types)
    signal_args = (body.approved, body.resume_from_step, body.comments or "")
    logger.info("Sending review_result signal workflow_id=%s run_id=%s approved=%s", workflow_id, run_id, body.approved)
    try:
        await handle.signal("review_result", args=signal_args)
    except Exception as e:
        logger.exception("Signal review_result failed")
        raise HTTPException(status_code=502, detail=f"Signal failed: {e!s}")
    return {"ok": "signal sent", "workflow_id": workflow_id, "run_id": run_id}


# @app.post("/workflows/{workflow_id}/signal/continue")
# async def signal_continue(workflow_id: str, body: ContinueSignalRequest) -> Dict[str, Any]:
#     """Send continue_after_fix signal after user has fixed and wants to run from the chosen step."""
#     client = _get_client()
#     run_id = (body.run_id or "").strip() or None
#     if not run_id:
#         h = client.get_workflow_handle(workflow_id)
#         desc = await h.describe()
#         run_id = _normalize_run_id(getattr(desc, "run_id", None))
#     handle = client.get_workflow_handle(workflow_id, run_id=run_id)
#     try:
#         await handle.signal("continue_after_fix", args=(body.comments or "",))
#     except Exception as e:
#         logger.exception("Signal continue_after_fix failed")
#         raise HTTPException(status_code=502, detail=f"Signal failed: {e!s}")
#     return {"ok": "signal sent", "workflow_id": workflow_id, "run_id": run_id}


@app.post("/workflows/{workflow_id}/signal/upload-complete")
async def signal_upload_complete(
    workflow_id: str,
    body: Optional[UploadCompleteSignalRequest] = Body(None),
) -> Dict[str, Any]:
    """Send upload_complete signal so workflow proceeds from upload step to next (e.g. list_excel_files)."""
    client = _get_client()
    rid = (body.run_id if body else None) or ""
    rid = rid.strip() or None
    if not rid:
        h = client.get_workflow_handle(workflow_id)
        desc = await h.describe()
        rid = _normalize_run_id(getattr(desc, "run_id", None))
    handle = client.get_workflow_handle(workflow_id, run_id=rid)
    try:
        await handle.signal("upload_complete")
    except Exception as e:
        logger.exception("Signal upload_complete failed")
        raise HTTPException(status_code=502, detail=f"Signal failed: {e!s}")
    return {"ok": "signal sent", "workflow_id": workflow_id, "run_id": rid}


@app.post("/workflows/{workflow_id}/signal/zip-password")
async def signal_zip_password(workflow_id: str, body: ZipPasswordSignalRequest) -> Dict[str, Any]:
    """Send zip_password signal with user-entered password so workflow proceeds with encrypted zip (FundPackageWorkflow)."""
    if not (body.password or "").strip():
        raise HTTPException(status_code=400, detail="password 不能为空")
    client = _get_client()
    rid = (body.run_id or "").strip() or None
    if not rid:
        h = client.get_workflow_handle(workflow_id)
        desc = await h.describe()
        rid = _normalize_run_id(getattr(desc, "run_id", None))
    handle = client.get_workflow_handle(workflow_id, run_id=rid)
    try:
        await handle.signal("zip_password", args=[body.password.strip()])
    except Exception as e:
        logger.exception("Signal zip_password failed")
        raise HTTPException(status_code=502, detail=f"Signal failed: {e!s}")
    return {"ok": "signal sent", "workflow_id": workflow_id, "run_id": rid}


@app.get("/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "temporal_connected": _temporal_client is not None}


@app.get("/tools")
def list_tools() -> Dict[str, Any]:
    """返回所有已注册 tools 的元数据（含 autofabric.tools 与 tools 模块），供前端展示。"""
    try:
        from autofabric.tools.registry import get_all_tools
        tools_list = list(get_all_tools())
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Tools 加载失败: {e!s}")
    try:
        from tools import list_metadata as list_new_tools_meta
        for meta in list_new_tools_meta():
            # Merge new tools module (file_upload, zip_extract, approval) into same list
            tools_list.append({
                "id": meta.get("name", ""),
                "name": meta.get("name", ""),
                "description": meta.get("description", ""),
                "input_schema": meta.get("input_schema"),
                "config_schema": meta.get("config_schema"),
                "category": meta.get("category", "tools_module"),
            })
    except Exception:
        pass
    return {"tools": tools_list}


@app.get("/compute/factors")
def list_compute_factors() -> Dict[str, Any]:
    """返回计算引擎已注册的所有计算因子（元数据），供前端「计算引擎」页展示。"""
    try:
        from autofabric.compute import get_all_factors
        factors = get_all_factors()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"计算因子加载失败: {e!s}")
    return {"factors": factors}


def _list_workflow_config_types() -> List[str]:
    """Return workflow_type names for config files that have a 'steps' array (workflow definitions)."""
    types = []
    for path in sorted(_CONFIG_DIR.glob("*.json")):
        name = path.stem
        if name == "defaults":
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("steps"), list):
                types.append(name)
        except (json.JSONDecodeError, OSError):
            continue
    return types


@app.get("/config/workflows")
def list_workflow_configs() -> Dict[str, Any]:
    """List configured workflows (definitions), not run instances. Each has workflow_type, description, steps_count."""
    out = []
    for wf_type in _list_workflow_config_types():
        try:
            config = _load_workflow_config(wf_type)
            steps = config.get("steps") or []
            out.append({
                "workflow_type": wf_type,
                "description": config.get("description") or "",
                "steps_count": len(steps),
                "params": config.get("params") or {},
            })
        except FileNotFoundError:
            continue
    return {"workflows": out}


def _is_approval_step_in_config(s: Dict[str, Any]) -> bool:
    """True if step is signal/approval (no rollback to this step)."""
    t = (s.get("type") or s.get("id") or "").lower()
    return t in ("signal", "approval", "wait_review")


def _enrich_workflow_config_ui(config: Dict[str, Any]) -> Dict[str, Any]:
    """Add rollback_step_ids and approval_step_id for frontend (from config or computed from steps)."""
    out = dict(config)
    steps = config.get("steps") or []
    if "rollback_step_ids" not in out and steps:
        out["rollback_step_ids"] = [s.get("id") or s.get("type") or str(i) for i, s in enumerate(steps) if not _is_approval_step_in_config(s)]
    if "approval_step_id" not in out and steps:
        approval = next((s for s in reversed(steps) if _is_approval_step_in_config(s)), None)
        out["approval_step_id"] = (approval.get("id") or approval.get("type") or "approval") if approval else "approval"
    return out


@app.get("/config/workflows/{workflow_type}")
def get_workflow_config(workflow_type: str) -> Dict[str, Any]:
    """Get full workflow config (steps, params, result) plus rollback_step_ids and approval_step_id for UI."""
    try:
        config = _load_workflow_config(workflow_type)
        return _enrich_workflow_config_ui(config)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Config not found: {workflow_type}.json")


# @app.get("/config/defaults")
# def get_config_defaults() -> Dict[str, str]:
#     """返回默认的输入目录和工作目录（可通过 config/defaults.json 或环境变量修改）。"""
#     return _load_defaults_config()
