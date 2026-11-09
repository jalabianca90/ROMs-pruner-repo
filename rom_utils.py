import os
import hashlib
import zipfile
import sys
import io
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict, Counter
import shutil

# Force UTF-8 for terminal output on Windows
if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

class ROMManager:
    """
    A professional ROM library curation engine.
    Handles discovery, deduplication, space assessment, and safe transfers.
    """
    
    # Standard ROM extensions for general discovery
    ROM_EXTENSIONS = {
        '.zip', '.7z', '.rar', '.iso', '.chd', '.bin', '.cue', '.pbp', '.img', '.m3u', 
        '.sfc', '.smc', '.gba', '.gb', '.gbc', '.n64', '.z64', '.v64', '.nds', 
        '.nes', '.snes', '.md', '.gen', '.sms', '.gg', '.ngp', '.wsc', '.rom', 
        '.gdi', '.lcd', '.vhd', '.cdi'
    }
    
    # Files that should be ignored during ROM counting/transfer
    NOISE_EXTENSIONS = {'.xml', '.html', '.txt', '.ini', '.json', '.log', '.url', '.lnk', '.jpg', '.png', '.gif'}

    def __init__(self):
        pass

    # --- Assessment & Discovery ---

    def get_free_space(self, path):
        """
        Returns the free space of the drive containing the given path in bytes.
        """
        try:
            # Use os.statvfs on Unix or shutil.disk_usage on Windows
            usage = shutil.disk_usage(path)
            return usage.free
        except Exception as e:
            print(f"Error checking free space for {path}: {e}")
            return 0

    def get_library_stats(self, root_dir):
        """
        Performs an 'honest' filesystem scan. 
        Counts every file that isn't in NOISE_EXTENSIONS.
        """
        total_files = 0
        total_size = 0
        system_counts = Counter()
        
        for root, _, files in os.walk(root_dir):
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in self.NOISE_EXTENSIONS:
                    continue
                
                file_path = os.path.join(root, file)
                try:
                    rel_path = os.path.relpath(file_path, root_dir)
                    path_parts = Path(rel_path).parts
                    system_name = path_parts[0] if path_parts else "Root"
                    
                    file_stat = os.stat(file_path)
                    total_files += 1
                    total_size += file_stat.st_size
                    system_counts[system_name] += 1
                except Exception:
                    continue
        
        return {
            'total_files': total_files,
            'total_size_bytes': total_size,
            'total_size_gb': total_size / (1024**3),
            'system_breakdown': dict(system_counts)
        }

    # --- Deduplication & Manifests ---

    def get_file_hash(self, file_path, block_size=65536):
        """
        Generates an MD5 hash. For ZIPs, hashes the first internal file to identify the ROM.
        """
        try:
            ext = Path(file_path).suffix.lower()
            if ext == '.zip':
                with zipfile.ZipFile(file_path, 'r') as z:
                    files = [f for f in z.namelist() if not z.getinfo(f).is_dir()]
                    if not files: return "empty_zip"
                    with z.open(files[0]) as f:
                        hasher = hashlib.md5()
                        while chunk := f.read(block_size): hasher.update(chunk)
                        return hasher.hexdigest()
            
            hasher = hashlib.md5()
            with open(file_path, 'rb') as f:
                while chunk := f.read(block_size): hasher.update(chunk)
            return hasher.hexdigest()
        except Exception as e:
            return f"error_{e}"

    def generate_transfer_manifest(self, source_folder, target_folder, extension_filter=None):
        """
        Creates a plan for transferring files.
        - extension_filter: If provided, only files with these extensions are included (e.g., {'.iso', '.cso'}).
        - Deduplication: Uses (filename, size) first, then falls back to MD5 hash.
        """
        # 1. Index target by (filename, size) for fast lookup
        target_index = {} 
        if os.path.exists(target_folder):
            for root, _, files in os.walk(target_folder):
                for file in files:
                    path = os.path.join(root, file)
                    try:
                        size = os.stat(path).st_size
                        target_index[(file.lower(), size)] = path
                    except Exception:
                        continue
        
        manifest = []
        for root, _, files in os.walk(source_folder):
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                
                # Apply extension filter if provided (Clean Transfer)
                if extension_filter and ext not in extension_filter:
                    continue
                
                # Always skip noise unless specifically requested via filter
                if not extension_filter and ext in self.NOISE_EXTENSIONS:
                    continue
                    
                source_path = os.path.join(root, file)
                try:
                    source_size = os.stat(source_path).st_size
                    source_key = (file.lower(), source_size)
                    
                    if source_key not in target_index:
                        manifest.append({
                            'filename': file,
                            'source_path': source_path,
                            'target_path': os.path.join(target_folder, file),
                            'size_bytes': source_size,
                            'size_mb': source_size / (1024*1024),
                            'hash': 'not_hashed'
                        })
                    else:
                        # Deep verify
                        target_path = target_index[source_key]
                        if self.get_file_hash(source_path) != self.get_file_hash(target_path):
                            manifest.append({
                                'filename': file,
                                'source_path': source_path,
                                'target_path': os.path.join(target_folder, file),
                                'size_bytes': source_size,
                                'size_mb': source_size / (1024*1024),
                                'hash': 'diff_hash'
                            })
                except Exception:
                    continue
        
        return manifest

    # --- Execution & Verification ---

    def verify_transfer_space(self, manifest, target_path):
        """
        Checks if the target drive has enough space for the manifest.
        Returns (bool, free_gb, required_gb).
        """
        required_bytes = sum(item['size_bytes'] for item in manifest)
        free_bytes = self.get_free_space(target_path)
        
        return (free_bytes >= required_bytes), (free_bytes / 1024**3), (required_bytes / 1024**3)

    def execute_transfer(self, manifest):
        """
        Copies files listed in the manifest.
        Returns (copied_count, errors).
        """
        copied_count = 0
        errors = []
        for item in manifest:
            try:
                os.makedirs(os.path.dirname(item['target_path']), exist_ok=True)
                shutil.copy2(item['source_path'], item['target_path'])
                copied_count += 1
            except Exception as e:
                errors.append(f"{item['filename']}: {e}")
        return copied_count, errors

    # --- Legacy / Helper Methods ---

    def parse_gameslist(self, root_dir):
        found_roms = []
        target_filenames = {'gameslist.xml', 'gamelist.xml'}
        for root, _, files in os.walk(root_dir):
            for file in files:
                if file.lower() in target_filenames:
                    xml_path = os.path.join(root, file)
                    try:
                        tree = ET.parse(xml_path)
                        root_node = tree.getroot()
                        for game in root_node.findall('game'):
                            path_node = game.find('path')
                            if path_node is not None and path_node.text:
                                full_path = os.path.normpath(os.path.join(root, path_node.text))
                                if os.path.exists(full_path):
                                    found_roms.append(full_path)
                    except Exception:
                        pass
        return found_roms
