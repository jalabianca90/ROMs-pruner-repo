import os
import hashlib
import zipfile
from pathlib import Path
from typing import Optional

class RomHasher:
    """
    Hashing engine for ROMs. Supports full hashing, fast head/tail sample hashing,
    and inner archive payload inspection (e.g., zip files).
    """

    @staticmethod
    def get_sample_hash(file_path: str, block_size: int = 65536) -> str:
        """
        Fast sampling hash: Combines file size with first and last 64KB chunks.
        Ideal for quickly finding candidate duplicates among large disk images (ISO, CHD).
        """
        try:
            size = os.path.getsize(file_path)
            hasher = hashlib.md5()
            hasher.update(str(size).encode('utf-8'))
            
            with open(file_path, 'rb') as f:
                head = f.read(block_size)
                hasher.update(head)
                if size > block_size * 2:
                    f.seek(-block_size, os.SEEK_END)
                    tail = f.read(block_size)
                    hasher.update(tail)
            return f"sample:{hasher.hexdigest()}"
        except Exception as e:
            return f"error:{e}"

    @staticmethod
    def get_full_hash(file_path: str, algo: str = "md5", block_size: int = 65536) -> str:
        """
        Computes standard MD5 or SHA-256 for a file.
        For ZIP archives, inspects the first non-directory payload file to ensure
        differently packed identical ROMs match.
        """
        try:
            ext = Path(file_path).suffix.lower()
            if ext == '.zip':
                try:
                    with zipfile.ZipFile(file_path, 'r') as z:
                        files = [f for f in z.namelist() if not z.getinfo(f).is_dir()]
                        if not files:
                            return "empty_zip"
                        with z.open(files[0]) as f:
                            hasher = hashlib.md5() if algo == "md5" else hashlib.sha256()
                            while chunk := f.read(block_size):
                                hasher.update(chunk)
                            return hasher.hexdigest()
                except (zipfile.BadZipFile, Exception):
                    # Fallback to normal file hashing if zip is corrupted or unsupported
                    pass

            hasher = hashlib.md5() if algo == "md5" else hashlib.sha256()
            with open(file_path, 'rb') as f:
                while chunk := f.read(block_size):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except Exception as e:
            return f"error:{e}"
