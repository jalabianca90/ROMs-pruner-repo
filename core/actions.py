import os
import shutil
from pathlib import Path
from typing import List, Dict, Tuple, Callable, Optional
from core.models import ActionItem, ActionPlan

class ActionEngine:
    """
    Executes curation action plans safely:
    - Quarantine (moves files to quarantine directory mirroring system structure)
    - Transfer/Copy (copies curated set to target destination with space verification)
    - Permanent Deletion
    """

    @staticmethod
    def get_free_space(path: str) -> int:
        try:
            return shutil.disk_usage(path).free
        except Exception:
            return 0

    @classmethod
    def execute_plan(
        cls,
        plan: ActionPlan,
        mode: str,
        source_root: str,
        quarantine_root: Optional[str] = None,
        target_root: Optional[str] = None,
        progress_cb: Optional[Callable[[int, int, str, str], None]] = None
    ) -> Dict[str, any]:
        """
        Executes items in the ActionPlan according to the selected mode.
        """
        if mode == "dry_run":
            return {
                "status": "dry_run_completed",
                "processed": 0,
                "errors": []
            }

        # Filter items that actually require action
        actionable_items = [item for item in plan.items if item.action in ("quarantine", "delete", "copy")]
        total = len(actionable_items)
        processed = 0
        errors = []

        # Space check if copying
        if mode == "copy" and target_root:
            total_req_bytes = sum(i.size_bytes for i in actionable_items)
            free_bytes = cls.get_free_space(target_root)
            if free_bytes < total_req_bytes:
                return {
                    "status": "error",
                    "message": f"Insufficient space on target! Required: {total_req_bytes / (1024**3):.2f} GB, Available: {free_bytes / (1024**3):.2f} GB",
                    "processed": 0,
                    "errors": ["Insufficient disk space"]
                }

        for idx, item in enumerate(actionable_items):
            src = item.source_path
            filename = item.filename
            
            try:
                if not os.path.exists(src):
                    continue

                if mode == "quarantine":
                    q_root = quarantine_root or os.path.join(source_root, "_Quarantine")
                    # Preserve relative system structure inside quarantine
                    rel_path = os.path.relpath(src, source_root)
                    dest_path = os.path.join(q_root, rel_path)
                    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                    shutil.move(src, dest_path)
                    item.target_path = dest_path
                    status = "quarantined"

                elif mode == "copy":
                    if not target_root:
                        raise ValueError("Target directory required for copy mode")
                    rel_path = os.path.relpath(src, source_root)
                    dest_path = os.path.join(target_root, rel_path)
                    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                    shutil.copy2(src, dest_path)
                    item.target_path = dest_path
                    status = "copied"

                elif mode == "delete":
                    os.remove(src)
                    status = "deleted"
                else:
                    status = "skipped"

                processed += 1
                if progress_cb:
                    progress_cb(idx + 1, total, filename, status)

            except Exception as e:
                errors.append(f"Failed to process {filename}: {e}")
                if progress_cb:
                    progress_cb(idx + 1, total, filename, f"error: {e}")

        return {
            "status": "success" if not errors else "completed_with_errors",
            "processed": processed,
            "errors": errors
        }
