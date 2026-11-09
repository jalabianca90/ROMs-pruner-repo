import os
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
