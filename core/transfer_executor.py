import ctypes
import os
import shutil
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.actions import ActionEngine

FAT32_MAX_FILE_BYTES = (4 * 1024 * 1024 * 1024) - 1  # 4 GiB - 1 byte


class TransferCancelled(Exception):
    """Raised when transfer execution is cancelled cooperatively."""


def get_filesystem_type(path: str) -> str:
    """Return filesystem name (e.g. 'NTFS', 'exFAT', 'FAT32') on Windows, or '' otherwise."""
    if os.name != "nt":
        return ""
    try:
        drive = os.path.splitdrive(os.path.abspath(path))[0]
        if not drive:
            return ""
        root = drive + "\\"
        fs_buf = ctypes.create_unicode_buffer(256)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root),
            None,
            0,
            None,
            None,
            None,
            fs_buf,
            ctypes.sizeof(fs_buf) // ctypes.sizeof(ctypes.c_wchar),
        )
        return fs_buf.value if ok else ""
    except Exception:
        return ""


class TransferExecutor:
    """
    Executes reviewed two-directory transfer/prune plans with pre-flight
    free-space & FAT32 checks, atomic .part copies, size verification,
    optional quarantine, and cooperative cancellation.
    """

    @staticmethod
    def _dest_path_for_copy(src_path: str, src_root: str, dest_root: str, system: str) -> str:
        """Preserve relative subfolder structure when possible, else place under <dest_root>/<system>/<filename>."""
        try:
            rel = os.path.relpath(src_path, src_root)
            if not rel.startswith(".."):
                return os.path.join(dest_root, rel)
        except ValueError:
            pass
        filename = os.path.basename(src_path)
        return os.path.join(dest_root, system, filename) if system else os.path.join(dest_root, filename)

    @staticmethod
    def _quarantine_file(file_path: str, root_dir: str, quarantine_dir: Optional[str] = None) -> str:
        q_root = quarantine_dir or os.path.join(root_dir, "_Quarantine")
        try:
            rel = os.path.relpath(file_path, root_dir)
            if rel.startswith(".."):
                rel = os.path.basename(file_path)
        except ValueError:
            rel = os.path.basename(file_path)

        dest = os.path.join(q_root, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest):
            base, ext = os.path.splitext(dest)
            idx = 1
            while os.path.exists(f"{base}_{idx}{ext}"):
                idx += 1
            dest = f"{base}_{idx}{ext}"
        shutil.move(file_path, dest)
        return dest

    @classmethod
    def preflight_check(
        cls,
        dir_a: str,
        dir_b: str,
        items: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not os.path.isdir(dir_a):
            raise ValueError(f"Directory A does not exist: {dir_a}")
        if not os.path.isdir(dir_b):
            raise ValueError(f"Directory B does not exist: {dir_b}")

        bytes_needed_a = 0
        bytes_needed_b = 0
        fat32_violations: List[str] = []

        fs_a = get_filesystem_type(dir_a).upper()
        fs_b = get_filesystem_type(dir_b).upper()

        for item in items:
            action = item.get("action", "skip")
            rom_a = item.get("rom_a")
            rom_b = item.get("rom_b")

            if action in ("copy_a_to_b", "move_a_to_b", "replace_b_with_a") and rom_a:
                sz = int(rom_a.get("size_bytes", 0))
                bytes_needed_b += sz
                if fs_b == "FAT32" and sz > FAT32_MAX_FILE_BYTES:
                    fat32_violations.append(f"B (FAT32): {rom_a.get('filename')} ({sz} bytes)")

            elif action in ("copy_b_to_a", "move_b_to_a", "replace_a_with_b") and rom_b:
                sz = int(rom_b.get("size_bytes", 0))
                bytes_needed_a += sz
                if fs_a == "FAT32" and sz > FAT32_MAX_FILE_BYTES:
                    fat32_violations.append(f"A (FAT32): {rom_b.get('filename')} ({sz} bytes)")

        free_a = ActionEngine.get_free_space(dir_a)
        free_b = ActionEngine.get_free_space(dir_b)

        errors: List[str] = []
        if bytes_needed_a > free_a:
            errors.append(f"Insufficient free space on Directory A: need {bytes_needed_a} bytes, have {free_a} bytes.")
        if bytes_needed_b > free_b:
            errors.append(f"Insufficient free space on Directory B: need {bytes_needed_b} bytes, have {free_b} bytes.")
        if fat32_violations:
            errors.append("FAT32 4 GB file size limit exceeded for: " + "; ".join(fat32_violations))

        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "bytes_needed_a": bytes_needed_a,
            "bytes_needed_b": bytes_needed_b,
            "free_space_a": free_a,
            "free_space_b": free_b,
            "fs_a": fs_a,
            "fs_b": fs_b,
        }

    @staticmethod
    def _atomic_copy_verified(src_path: str, dest_path: str) -> int:
        if not os.path.isfile(src_path):
            raise FileNotFoundError(f"Source file not found: {src_path}")
        src_size = os.path.getsize(src_path)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        part_path = f"{dest_path}.part"
        try:
            shutil.copy2(src_path, part_path)
            part_size = os.path.getsize(part_path)
            if part_size != src_size:
                raise IOError(f"Size mismatch after copy ({part_size} != {src_size})")
            os.replace(part_path, dest_path)
            return src_size
        except Exception:
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            raise

    @classmethod
    def execute(
        cls,
        dir_a: str,
        dir_b: str,
        items: List[Dict[str, Any]],
        delete_mode: str = "quarantine",
        quarantine_dir_a: Optional[str] = None,
        quarantine_dir_b: Optional[str] = None,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
        cancel_event: Optional[Any] = None,
    ) -> Dict[str, Any]:
        preflight = cls.preflight_check(dir_a, dir_b, items)
        if not preflight["ok"]:
            raise ValueError("Pre-flight check failed: " + " ".join(preflight["errors"]))

        actionable = [it for it in items if it.get("action", "skip") != "skip"]
        total = len(actionable)

        summary = {
            "copied": 0,
            "moved": 0,
            "replaced": 0,
            "deleted": 0,
            "skipped": len(items) - total,
            "failed": 0,
            "bytes_copied_to_a": 0,
            "bytes_copied_to_b": 0,
            "bytes_freed_a": 0,
            "bytes_freed_b": 0,
            "errors": [],
            "cancelled": False,
        }

        def remove_file(path: str, root: str, q_dir: Optional[str]) -> int:
            sz = os.path.getsize(path) if os.path.isfile(path) else 0
            if delete_mode == "permanent":
                os.remove(path)
            else:
                cls._quarantine_file(path, root, q_dir)
            return sz

        for idx, item in enumerate(actionable, start=1):
            if cancel_event and cancel_event.is_set():
                summary["cancelled"] = True
                break

            action = item.get("action", "skip")
            system = item.get("system", "")
            rom_a = item.get("rom_a")
            rom_b = item.get("rom_b")
            label = (rom_a or rom_b or {}).get("filename", item.get("id", ""))

            if progress_cb:
                progress_cb(idx, total, f"{action}: {label}")

            try:
                if action == "copy_a_to_b" and rom_a:
                    dest = cls._dest_path_for_copy(rom_a["path"], dir_a, dir_b, system)
                    sz = cls._atomic_copy_verified(rom_a["path"], dest)
                    summary["copied"] += 1
                    summary["bytes_copied_to_b"] += sz

                elif action == "copy_b_to_a" and rom_b:
                    dest = cls._dest_path_for_copy(rom_b["path"], dir_b, dir_a, system)
                    sz = cls._atomic_copy_verified(rom_b["path"], dest)
                    summary["copied"] += 1
                    summary["bytes_copied_to_a"] += sz

                elif action == "move_a_to_b" and rom_a:
                    dest = cls._dest_path_for_copy(rom_a["path"], dir_a, dir_b, system)
                    sz = cls._atomic_copy_verified(rom_a["path"], dest)
                    freed = remove_file(rom_a["path"], dir_a, quarantine_dir_a)
                    summary["moved"] += 1
                    summary["bytes_copied_to_b"] += sz
                    summary["bytes_freed_a"] += freed

                elif action == "move_b_to_a" and rom_b:
                    dest = cls._dest_path_for_copy(rom_b["path"], dir_b, dir_a, system)
                    sz = cls._atomic_copy_verified(rom_b["path"], dest)
                    freed = remove_file(rom_b["path"], dir_b, quarantine_dir_b)
                    summary["moved"] += 1
                    summary["bytes_copied_to_a"] += sz
                    summary["bytes_freed_b"] += freed

                elif action == "replace_b_with_a" and rom_a:
                    if rom_b and os.path.isfile(rom_b["path"]):
                        dest = rom_b["path"]
                        freed = remove_file(rom_b["path"], dir_b, quarantine_dir_b)
                        summary["bytes_freed_b"] += freed
                    else:
                        dest = cls._dest_path_for_copy(rom_a["path"], dir_a, dir_b, system)
                    sz = cls._atomic_copy_verified(rom_a["path"], dest)
                    summary["replaced"] += 1
                    summary["bytes_copied_to_b"] += sz

                elif action == "replace_a_with_b" and rom_b:
                    if rom_a and os.path.isfile(rom_a["path"]):
                        dest = rom_a["path"]
                        freed = remove_file(rom_a["path"], dir_a, quarantine_dir_a)
                        summary["bytes_freed_a"] += freed
                    else:
                        dest = cls._dest_path_for_copy(rom_b["path"], dir_b, dir_a, system)
                    sz = cls._atomic_copy_verified(rom_b["path"], dest)
                    summary["replaced"] += 1
                    summary["bytes_copied_to_a"] += sz

                elif action == "delete_a" and rom_a and os.path.isfile(rom_a["path"]):
                    freed = remove_file(rom_a["path"], dir_a, quarantine_dir_a)
                    summary["deleted"] += 1
                    summary["bytes_freed_a"] += freed

                elif action == "delete_b" and rom_b and os.path.isfile(rom_b["path"]):
                    freed = remove_file(rom_b["path"], dir_b, quarantine_dir_b)
                    summary["deleted"] += 1
                    summary["bytes_freed_b"] += freed

                elif action == "delete_both":
                    if rom_a and os.path.isfile(rom_a["path"]):
                        summary["bytes_freed_a"] += remove_file(rom_a["path"], dir_a, quarantine_dir_a)
                        summary["deleted"] += 1
                    if rom_b and os.path.isfile(rom_b["path"]):
                        summary["bytes_freed_b"] += remove_file(rom_b["path"], dir_b, quarantine_dir_b)
                        summary["deleted"] += 1

            except Exception as e:
                summary["failed"] += 1
                summary["errors"].append(f"{label} ({action}): {e}")

        return summary
