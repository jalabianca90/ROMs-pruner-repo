from rom_utils import ROMManager

def run_stats():
    manager = ROMManager()
    try:
        path = r'C:\RetroBat\roms'
        stats = manager.get_library_stats(path)
        print("\n--- Library Stats ---")
        print(f"Total ROMs: {stats['total_files']}")
        print(f"Total Size: {stats['total_size_gb']:.2f} GB")
        print("\nSystem Breakdown:")
        # Sort by count descending for better readability
        sorted_systems = sorted(stats['system_breakdown'].items(), key=lambda x: x[1], reverse=True)
        for system, count in sorted_systems:
            print(f" {system}: {count}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    run_stats()
