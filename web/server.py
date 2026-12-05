import os
import time
import threading
import asyncio
from typing import Dict, Any, Optional, List
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.models import PipelineConfig, ActionPlan, ActionItem
from core.scanner import RomScanner
from core.pipeline import PipelineOrchestrator
from core.actions import ActionEngine
from core.comparator import DirectoryComparator, ComparisonCancelled
from core.transfer_executor import TransferExecutor

app = FastAPI(title="ROMs Pruner Suite")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global pipeline state manager
class AppState:
    def __init__(self):
        self.lock = threading.Lock()
        self.is_running: bool = False
        self.is_executing: bool = False
        self.progress_pct: int = 0
        self.current_stage: str = "Idle"
        self.log_message: str = "Ready"
        self.current_plan: Optional[ActionPlan] = None
        self.orchestrator: Optional[PipelineOrchestrator] = None
        self.config: Optional[PipelineConfig] = None
        self.execution_result: Optional[Dict[str, Any]] = None
        self.active_websockets: List[WebSocket] = []

    def log(self, stage: str, step: int, total_steps: int, msg: str):
        with self.lock:
            self.current_stage = stage
            self.progress_pct = int((step / total_steps) * 100) if total_steps > 0 else 0
            self.log_message = msg

state = AppState()

# Request Models
class PipelineConfigRequest(BaseModel):
    source_path: str
    target_path: Optional[str] = None
    quarantine_path: Optional[str] = None
    selected_systems: List[str] = []
    search_depth: int = 0
    run_dedup: bool = True
    dedup_strategy: str = "both"
    hash_algorithm: str = "fast_md5"
    inspect_archives: bool = True
    match_by_serial: bool = True
    match_by_gamelist: bool = True
    run_database_audit: bool = True
    custom_dat_dir: Optional[str] = None
    run_1g1r: bool = True
    region_priority: List[str] = ["USA", "World", "Europe", "Japan"]
    prioritize_revisions: bool = True
    exclude_betas: bool = True
    exclude_prototypes: bool = True
    exclude_unlicensed: bool = False
    exclude_demos: bool = True
    run_gamelist_audit: bool = True
    action_mode: str = "quarantine"

class OverrideRequest(BaseModel):
    source_path: str
    new_action: str  # 'keep', 'quarantine', 'delete', 'copy'

class ExecuteRequest(BaseModel):
    action_mode: Optional[str] = None

# --- API Endpoints ---

@app.get("/api/database/status")
def get_database_status(custom_dir: Optional[str] = None):
    """
    Returns discovery status for official databases (No-Intro / Libretro RDB).
    """
    from core.dat_engine import DatEngine
    engine = DatEngine(custom_dat_dir=custom_dir)
    status = engine.get_database_status()
    db_count = 0
    if status.get("has_databases") and status.get("database_dir"):
        try:
            db_count = len([f for f in os.listdir(status["database_dir"]) if f.endswith('.rdb') or f.endswith('.dat')])
        except Exception:
            pass
    status["database_count"] = db_count
    return status

@app.get("/api/systems")
def get_systems(path: str):
    """
    Returns available systems and file counts for the given library directory.
    """
    if not os.path.isdir(path):
        raise HTTPException(status_code=400, detail="Invalid directory path")
    scanner = RomScanner()
    systems = scanner.get_available_systems(path)
    return {"path": path, "systems": systems}

@app.post("/api/pipeline/start")
def start_pipeline(req: PipelineConfigRequest):
    if state.is_running:
        raise HTTPException(status_code=409, detail="Pipeline analysis is already running")

    if not os.path.isdir(req.source_path):
        raise HTTPException(status_code=400, detail="Source directory does not exist")

    cfg = PipelineConfig(
        source_path=req.source_path,
        target_path=req.target_path,
        quarantine_path=req.quarantine_path,
        selected_systems=req.selected_systems,
        search_depth=req.search_depth,
        run_dedup=req.run_dedup,
        dedup_strategy=req.dedup_strategy,
        hash_algorithm=req.hash_algorithm,
        inspect_archives=req.inspect_archives,
        match_by_serial=req.match_by_serial,
        match_by_gamelist=req.match_by_gamelist,
        run_database_audit=req.run_database_audit,
        custom_dat_dir=req.custom_dat_dir,
        run_1g1r=req.run_1g1r,
        region_priority=req.region_priority,
        prioritize_revisions=req.prioritize_revisions,
        exclude_betas=req.exclude_betas,
        exclude_prototypes=req.exclude_prototypes,
        exclude_unlicensed=req.exclude_unlicensed,
        exclude_demos=req.exclude_demos,
        run_gamelist_audit=req.run_gamelist_audit,
        action_mode=req.action_mode
    )

    state.config = cfg
    state.is_running = True
    state.current_plan = None
    state.execution_result = None

    def worker():
        try:
            orchestrator = PipelineOrchestrator(cfg)
            state.orchestrator = orchestrator
            plan = orchestrator.run(progress_cb=state.log)
            with state.lock:
                state.current_plan = plan
                state.is_running = False
                state.current_stage = "Finished"
                state.progress_pct = 100
                state.log_message = "Analysis complete. Ready for review."
        except Exception as e:
            with state.lock:
                state.is_running = False
                state.current_stage = "Error"
                state.log_message = f"Error: {e}"

    threading.Thread(target=worker, daemon=True).start()
    return {"status": "started"}

@app.get("/api/pipeline/status")
def get_pipeline_status():
    with state.lock:
        return {
            "is_running": state.is_running,
            "is_executing": state.is_executing,
            "stage": state.current_stage,
            "progress_pct": state.progress_pct,
            "message": state.log_message,
            "has_plan": state.current_plan is not None
        }

@app.get("/api/pipeline/plan")
def get_action_plan():
    with state.lock:
        if not state.current_plan:
            raise HTTPException(status_code=404, detail="No action plan available. Run analysis first.")
        return state.current_plan.to_dict()

@app.post("/api/pipeline/override")
def override_action_item(req: OverrideRequest):
    """
    Allows user to change the action for a specific file (e.g. Keep vs Prune).
    """
    with state.lock:
        if not state.current_plan:
            raise HTTPException(status_code=404, detail="No action plan active")

        found = False
        for item in state.current_plan.items:
            if item.source_path.lower() == req.source_path.lower():
                item.action = req.new_action
                found = True
                break

        if not found and req.new_action in ("quarantine", "delete", "copy"):
            # Add item if it wasn't previously in plan
            state.current_plan.items.append(
                ActionItem(
                    source_path=req.source_path,
                    target_path=None,
                    action=req.new_action,
                    reason="User manual override",
                    size_bytes=os.path.getsize(req.source_path) if os.path.exists(req.source_path) else 0,
                    filename=os.path.basename(req.source_path)
                )
            )

        # Recalculate space saved
        actionable = [i for i in state.current_plan.items if i.action in ("quarantine", "delete")]
        state.current_plan.total_space_saved_bytes = sum(i.size_bytes for i in actionable)

        return {"status": "updated", "new_action": req.new_action}

@app.post("/api/pipeline/execute")
def execute_pipeline(req: ExecuteRequest):
    if state.is_executing:
        raise HTTPException(status_code=409, detail="Execution is already running")
    if not state.current_plan:
        raise HTTPException(status_code=400, detail="No action plan available to execute")

    mode = req.action_mode or (state.config.action_mode if state.config else "quarantine")
    state.is_executing = True

    def exec_worker():
        try:
            def exec_cb(curr: int, tot: int, filename: str, status: str):
                state.log("Executing", curr, tot, f"[{status.upper()}] {filename}")

            res = ActionEngine.execute_plan(
                plan=state.current_plan,
                mode=mode,
                source_root=state.config.source_path,
                quarantine_root=state.config.quarantine_path,
                target_root=state.config.target_path,
                progress_cb=exec_cb
            )
            with state.lock:
                state.execution_result = res
                state.is_executing = False
                state.current_stage = "Execution Completed"
                state.log_message = f"Done! Processed {res['processed']} files. Errors: {len(res['errors'])}"
        except Exception as e:
            with state.lock:
                state.is_executing = False
                state.current_stage = "Execution Error"
                state.log_message = f"Execution failed: {e}"

    threading.Thread(target=exec_worker, daemon=True).start()
    return {"status": "execution_started", "mode": mode}

@app.get("/api/pipeline/execution_result")
def get_execution_result():
    with state.lock:
        return {
            "is_executing": state.is_executing,
            "result": state.execution_result
        }

class CompareRequest(BaseModel):
    dir_a: str
    dir_b: str
    master: Optional[str] = None
    system_masters: Optional[Dict[str, str]] = None
    system_mapping: Optional[Dict[str, str]] = None
    mode: str = "merge"
    match_by: str = "normalized"
    unwanted_tags: Optional[List[str]] = None
    use_cache: bool = True

@app.post("/api/transfer/compare")
def compare_directories(req: CompareRequest):
    try:
        comparator = DirectoryComparator()
        return comparator.compare(
            dir_a=req.dir_a,
            dir_b=req.dir_b,
            master=req.master,
            system_masters=req.system_masters,
            system_mapping=req.system_mapping,
            mode=req.mode,
            match_by=req.match_by,
            unwanted_tags=req.unwanted_tags,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Comparison failed: {e}")

class CompareJobState:
    def __init__(self):
        self.lock = threading.Lock()
        self.is_running = False
        self.status = "idle"  # idle, running, completed, cancelled, error
        self.phase = ""
        self.count = 0
        self.detail = ""
        self.started_at: Optional[float] = None
        self.error: Optional[str] = None
        self.result: Optional[Dict[str, Any]] = None
        self.cancel_event = threading.Event()

compare_state = CompareJobState()

@app.post("/api/transfer/compare/start")
def start_compare_job(req: CompareRequest):
    with compare_state.lock:
        if compare_state.is_running:
            raise HTTPException(status_code=409, detail="A comparison scan is already running.")
        compare_state.is_running = True
        compare_state.status = "running"
        compare_state.phase = "Starting..."
        compare_state.count = 0
        compare_state.detail = ""
        compare_state.started_at = time.time()
        compare_state.error = None
        compare_state.result = None
        compare_state.cancel_event.clear()

    def progress_cb(phase: str, count: int, detail: str):
        with compare_state.lock:
            compare_state.phase = phase
            compare_state.count = count
            compare_state.detail = detail

    def worker():
        try:
            comparator = DirectoryComparator()
            result = comparator.compare(
                dir_a=req.dir_a,
                dir_b=req.dir_b,
                master=req.master,
                system_masters=req.system_masters,
                system_mapping=req.system_mapping,
                mode=req.mode,
                match_by=req.match_by,
                unwanted_tags=req.unwanted_tags,
                progress_cb=progress_cb,
                cancel_event=compare_state.cancel_event,
                use_cache=req.use_cache,
            )
            with compare_state.lock:
                compare_state.result = result
                compare_state.status = "completed"
                compare_state.phase = "Complete"
        except ComparisonCancelled:
            with compare_state.lock:
                compare_state.status = "cancelled"
                compare_state.phase = "Cancelled"
                compare_state.detail = "Scan stopped by user."
        except Exception as e:
            with compare_state.lock:
                compare_state.status = "error"
                compare_state.error = str(e)
        finally:
            with compare_state.lock:
                compare_state.is_running = False

    threading.Thread(target=worker, daemon=True).start()
    return {"status": "started"}

@app.get("/api/transfer/compare/status")
def get_compare_status():
    with compare_state.lock:
        elapsed = (time.time() - compare_state.started_at) if compare_state.started_at else 0.0
        return {
            "is_running": compare_state.is_running,
            "status": compare_state.status,
            "phase": compare_state.phase,
            "count": compare_state.count,
            "detail": compare_state.detail,
            "elapsed_seconds": round(elapsed, 1),
            "error": compare_state.error,
            "result": compare_state.result if compare_state.status == "completed" else None,
        }

@app.post("/api/transfer/compare/cancel")
def cancel_compare_job():
    with compare_state.lock:
        if not compare_state.is_running:
            return {"status": "not_running"}
        compare_state.cancel_event.set()
        compare_state.phase = "Stopping..."
        return {"status": "cancelling"}

class TransferExecuteRequest(BaseModel):
    dir_a: str
    dir_b: str
    items: List[Dict[str, Any]]
    delete_mode: str = "quarantine"
    quarantine_dir_a: Optional[str] = None
    quarantine_dir_b: Optional[str] = None
    confirmed: bool = False

class TransferExecJobState:
    def __init__(self):
        self.lock = threading.Lock()
        self.is_running = False
        self.status = "idle"  # idle, running, completed, error
        self.current = 0
        self.total = 0
        self.detail = ""
        self.started_at: Optional[float] = None
        self.error: Optional[str] = None
        self.result: Optional[Dict[str, Any]] = None
        self.cancel_event = threading.Event()

transfer_exec_state = TransferExecJobState()

@app.post("/api/transfer/preflight")
def transfer_preflight(req: TransferExecuteRequest):
    try:
        return TransferExecutor.preflight_check(req.dir_a, req.dir_b, req.items)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/transfer/execute/start")
def start_transfer_execute(req: TransferExecuteRequest):
    if not req.confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required before executing transfers.")
    with transfer_exec_state.lock:
        if transfer_exec_state.is_running:
            raise HTTPException(status_code=409, detail="A transfer execution is already running.")
        transfer_exec_state.is_running = True
        transfer_exec_state.status = "running"
        transfer_exec_state.current = 0
        transfer_exec_state.total = len([it for it in req.items if it.get("action", "skip") != "skip"])
        transfer_exec_state.detail = "Running pre-flight checks..."
        transfer_exec_state.started_at = time.time()
        transfer_exec_state.error = None
        transfer_exec_state.result = None
        transfer_exec_state.cancel_event.clear()

    def progress_cb(current: int, total: int, detail: str):
        with transfer_exec_state.lock:
            transfer_exec_state.current = current
            transfer_exec_state.total = total
            transfer_exec_state.detail = detail

    def worker():
        try:
            result = TransferExecutor.execute(
                dir_a=req.dir_a,
                dir_b=req.dir_b,
                items=req.items,
                delete_mode=req.delete_mode,
                quarantine_dir_a=req.quarantine_dir_a,
                quarantine_dir_b=req.quarantine_dir_b,
                progress_cb=progress_cb,
                cancel_event=transfer_exec_state.cancel_event,
            )
            with transfer_exec_state.lock:
                transfer_exec_state.result = result
                transfer_exec_state.status = "completed"
        except Exception as e:
            with transfer_exec_state.lock:
                transfer_exec_state.status = "error"
                transfer_exec_state.error = str(e)
        finally:
            with transfer_exec_state.lock:
                transfer_exec_state.is_running = False

    threading.Thread(target=worker, daemon=True).start()
    return {"status": "started"}

@app.get("/api/transfer/execute/status")
def get_transfer_execute_status():
    with transfer_exec_state.lock:
        elapsed = (time.time() - transfer_exec_state.started_at) if transfer_exec_state.started_at else 0.0
        return {
            "is_running": transfer_exec_state.is_running,
            "status": transfer_exec_state.status,
            "current": transfer_exec_state.current,
            "total": transfer_exec_state.total,
            "detail": transfer_exec_state.detail,
            "elapsed_seconds": round(elapsed, 1),
            "error": transfer_exec_state.error,
            "result": transfer_exec_state.result if transfer_exec_state.status == "completed" else None,
        }

@app.post("/api/transfer/execute/cancel")
def cancel_transfer_execute():
    with transfer_exec_state.lock:
        if not transfer_exec_state.is_running:
            return {"status": "not_running"}
        transfer_exec_state.cancel_event.set()
        transfer_exec_state.detail = "Stopping after current file..."
        return {"status": "cancelling"}

@app.get("/api/fs/browse")
def browse_filesystem(path: Optional[str] = None):
    """List drives (when path is empty) or subdirectories for the in-app folder picker."""
    if not path or not path.strip():
        drives = []
        if os.name == "nt":
            import string
            for letter in string.ascii_uppercase:
                drive = f"{letter}:\\"
                if os.path.exists(drive):
                    drives.append({"name": drive, "path": drive})
        else:
            drives.append({"name": "/", "path": "/"})
        return {"current": "", "parent": None, "entries": drives}

    target = os.path.abspath(path.strip())
    if not os.path.isdir(target):
        raise HTTPException(status_code=400, detail=f"Directory does not exist: {target}")

    parent = os.path.dirname(target)
    if parent == target:
        parent = ""  # At drive root, going up returns to drive list

    entries = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if entry.is_dir(follow_symlinks=False):
                    entries.append({"name": entry.name, "path": entry.path})
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied: {target}")

    entries.sort(key=lambda e: e["name"].lower())
    return {"current": target, "parent": parent, "entries": entries}

# Mount static frontend
static_dir = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/")
def serve_index():
    index_file = os.path.join(static_dir, "index.html")
    if os.path.isfile(index_file):
        return FileResponse(index_file)
    return JSONResponse({"message": "ROMs Pruner API is running. Static frontend not yet loaded."})
