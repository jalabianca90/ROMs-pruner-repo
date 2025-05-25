import os
import shutil
import argparse
import hashlib
import sys

# --- Custom Exception for Menu Return ---
class ReturnToMenu(Exception):
    """Custom exception to signal returning to the main menu."""
    pass

def find_roms(directory, extensions):
    rom_files = []
    for root, _, files in os.walk(directory):
        for file in files:
            if any(file.lower().endswith(ext.lower()) for ext in extensions):
                rom_files.append(os.path.join(root, file))
    return rom_files

def find_all_extensions_in_dir(directory):
    all_found_extensions = set() # Use a set to avoid duplicates
    for root, _, files in os.walk(directory):
        for file in files:
            _, ext = os.path.splitext(file)
            if ext: # Ensure there's an extension
                all_found_extensions.add(ext.lower())
    return sorted(list(all_found_extensions)) # Return sorted list

def organize_roms_by_system(rom_files, output_directory):
    system_mapping = {
        ".nes": "NES",
        ".smc": "SNES",
        ".sfc": "SNES",
        ".gb": "Game Boy",
        ".gbc": "Game Boy Color",
        ".gba": "Game Boy Advance",
        ".zip": "Various", #You might need more logic for ZIP files
        ".gg": "Gamegear"
    }

    os.makedirs(output_directory, exist_ok=True)

    copied_count = 0
    for rom_path in rom_files:
        _, filename = os.path.split(rom_path)
        _, extension = os.path.splitext(filename)
        system = system_mapping.get(extension.lower())
        if system:
            system_dir = os.path.join(output_directory, system)
            os.makedirs(system_dir, exist_ok=True)
            destination_path = os.path.join(system_dir, filename)
            try:
                # Check if source and dest are the same (already organized)
                if os.path.abspath(rom_path) == os.path.abspath(destination_path):
                    print(f"'{filename}' is already in its correct system folder. Skipping copy.")
                    continue

                shutil.copy2(rom_path, destination_path)
                print(f"Copied '{filename}' to '{system}'")
                copied_count += 1
            except shutil.SameFileError:
                 print(f"'{filename}' is already in '{system}' folder. Skipping copy.")
            except Exception as e:
                print(f"Error copying '{filename}': {e}")
        else:
            print(f"Could not determine system for '{filename}' - skipping organization.")
    if copied_count == 0 and rom_files:
        print("No new files were copied during organization (they might already be in place or no system was determined).")
    print(f"\nROM organization complete! Copied {copied_count} files.")

def calculate_sha256(file_path):
    hasher = hashlib.sha256()
    try:
        with open(file_path, 'rb') as file:
            while True:
                chunk = file.read(4096)  # Read in chunks to handle large files
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()
    except FileNotFoundError:
        print(f"Error: File not found at '{file_path}'")
        return None
    except Exception as e:
        print(f"Error reading file '{file_path}': {e}")
        return None
    
def find_roms_with_hashes(directory, extensions, recursive=True):
    rom_data = {}  # Dictionary to store hash: [list of file paths]
    if recursive:
        walker = os.walk(directory)
    else:
        # If not recursive, we just want files in the 'directory' itself
        # os.listdir will give files and subdirs. We need to filter for files later.
        try: # Add try-except for os.listdir in case directory is empty/inaccessible
            dir_contents = os.listdir(directory)
            files_in_current_level = [f for f in dir_contents if os.path.isfile(os.path.join(directory, f))]
            walker = [(directory, [], files_in_current_level)]
        except FileNotFoundError:
            print(f"Error: Directory '{directory}' not found for scanning.")
            return {}, {}
        except Exception as e:
            print(f"Error accessing directory '{directory}': {e}")
            return {}, {}

    for root, _, files in walker:
        for file in files:
            file_path = os.path.join(root, file)
            # Ensure it's a file if os.listdir was used in non-recursive mode
            if not os.path.isfile(file_path):
                continue # Skip if it's a directory in non-recursive mode

            if any(file.lower().endswith(ext.lower()) for ext in extensions):
                file_hash = calculate_sha256(file_path)
                if file_hash:
                    if file_hash in rom_data:
                        rom_data[file_hash].append(file_path)
                    else:
                        rom_data[file_hash] = [file_path]

    duplicate_roms = {
        hash_value: paths for hash_value, paths in rom_data.items() if len(paths) > 1
    }
    unique_roms = {
        hash_value: paths[0] for hash_value, paths in rom_data.items() if len(paths) == 1
    }
    return duplicate_roms, unique_roms

def handle_duplicates(duplicate_roms):
    if not duplicate_roms:
        print("No duplicate ROMs to handle.")
        return

    print("\nDuplicate ROM Management:")
    for hash_value, paths in duplicate_roms.items():
        print(f"\nHash: {hash_value}")
        for i, path in enumerate(paths):
            print(f"  [{i + 1}] {path}")

        while True:
            choices = input(
                f"Enter the numbers of the files to DELETE (comma-separated, 'k' to keep all, 'q' to quit): "
            ).lower()
            if choices == 'q':
                break
            elif choices == 'k':
                break
            elif choices == 'menu': # New: Return to main menu
                raise ReturnToMenu
            else:
                indices_to_delete = []
                for choice in choices.split(','):
                    try:
                        index = int(choice.strip()) - 1
                        if 0 <= index < len(paths):
                            indices_to_delete.append(index)
                        else:
                            print(f"Invalid choice: {choice}")
                    except ValueError:
                        print(f"Invalid input: {choice}")

                if indices_to_delete:
                    files_deleted = 0
                    indices_to_delete.sort(reverse=True)
                    for index in indices_to_delete:
                        file_to_delete = paths[index]
                        try:
                            os.remove(file_to_delete)
                            print(f"Deleted: {file_to_delete}")
                            files_deleted += 1
                        except Exception as e:
                            print(f"Error deleting '{file_to_delete}': {e}")
                    if files_deleted > 0:
                        print(f"Deleted {files_deleted} duplicate file(s) with hash '{hash_value}'.")
                    break
                elif choices:
                    continue
                else:
                    break

# --- Modified Menu-Driven Helper Functions ---

def get_user_input_with_menu_check(prompt):
    """Helper function to get input and check for 'menu' command."""
    user_input = input(prompt).strip().lower()
    if user_input == 'menu':
        raise ReturnToMenu # Signal to return to main menu
    return user_input

def get_input_directory_from_user():
    """Prompts the user for an input directory, defaulting to current."""
    default_dir = os.getcwd()
    while True:
        user_input = get_user_input_with_menu_check(f"Enter ROMs directory (default: '{default_dir}', press Enter to use default, 'menu' to return): ")
        input_dir = user_input if user_input else default_dir
        if os.path.isdir(input_dir):
            return input_dir
        else:
            print(f"Error: Directory '{input_dir}' not found. Please enter a valid path.")

def select_extensions_interactively(current_dir):
    """Allows user to interactively select extensions."""
    found_extensions = find_all_extensions_in_dir(current_dir)
    if not found_extensions:
        print("No files with extensions found in the directory to select from. Using default ROM extensions.")
        return [".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba"]
    else:
        print("\nFound the following file extensions:")
        for i, ext in enumerate(found_extensions):
            print(f"  [{i+1}] {ext}")

        while True:
            choices_str = get_user_input_with_menu_check("Enter numbers of extensions to INCLUDE (comma-separated, 'all' for all, 'none' to skip, 'menu' to return): ")
            if choices_str == 'none':
                return []
            elif choices_str == 'all':
                return found_extensions
            else:
                selected_extensions = []
                valid_choice = True
                for choice in choices_str.split(','):
                    try:
                        index = int(choice.strip()) - 1
                        if 0 <= index < len(found_extensions):
                            selected_extensions.append(found_extensions[index])
                        else:
                            print(f"Invalid number: {choice}. Please re-enter.")
                            valid_choice = False
                            break
                    except ValueError:
                        print(f"Invalid input: '{choice}'. Please re-enter numbers.")
                        valid_choice = False
                        break
                if valid_choice:
                    print(f"Selected extensions: {selected_extensions}")
                    return selected_extensions

def get_recursive_option_from_user():
    """Prompts user for recursive scan option."""
    while True:
        choice = get_user_input_with_menu_check("Scan subdirectories recursively? (y/n, default: y, 'menu' to return): ")
        if choice in ('y', ''):
            return True
        elif choice == 'n':
            return False
        else:
            print("Invalid input. Please enter 'y', 'n', or 'menu'.")


# --- Main Command Functions (now with error handling for ReturnToMenu) ---

def run_scan_duplicates():
    try:
        print("\n--- Scan Duplicates ---")
        input_dir = get_input_directory_from_user()
        extensions_to_use = select_extensions_interactively(input_dir)
        recursive_scan = get_recursive_option_from_user()

        print(f"\nInitiating scan for duplicates in '{input_dir}'...")
        print(f"Using extensions: {extensions_to_use}")
        print(f"Recursive scan: {recursive_scan}")

        duplicates, uniques = find_roms_with_hashes(input_dir, extensions_to_use, recursive=recursive_scan)

        total_duplicate_sets = len(duplicates)
        total_duplicate_files = sum(len(paths) for paths in duplicates.values())

        if total_duplicate_sets > 0:
            print(f"\nSummary: Found {total_duplicate_sets} sets of duplicate ROMs, totaling {total_duplicate_files} duplicate files.")
            handle_duplicates(duplicates)
        else:
            print("\nSummary: No duplicate ROMs found.")
    except ReturnToMenu:
        print("\nReturning to Main Menu...")
        # No further action needed, the main loop will restart the menu

def run_organize_roms():
    try:
        print("\n--- Organize ROMs by System ---")
        input_dir = get_input_directory_from_user()
        output_dir_prompt = f"Enter output directory for organized ROMs (default: '{os.path.join(input_dir, 'Organized_ROMs')}', 'menu' to return): "
        user_output_dir = get_user_input_with_menu_check(output_dir_prompt)
        output_dir = user_output_dir if user_output_dir else os.path.join(input_dir, 'Organized_ROMs')

        extensions_to_use = select_extensions_interactively(input_dir)
        recursive_scan = get_recursive_option_from_user()

        print(f"\nInitiating organization in '{input_dir}' to '{output_dir}'...")
        print(f"Using extensions: {extensions_to_use}")
        print(f"Recursive scan: {recursive_scan}")

        # Find all ROMs (duplicates and uniques) that match criteria
        duplicates_found, uniques_found = find_roms_with_hashes(input_dir, extensions_to_use, recursive_scan)
        all_rom_paths = []
        for paths in duplicates_found.values():
            all_rom_paths.extend(paths)
        for path in uniques_found.values():
            all_rom_paths.append(path)

        if not all_rom_paths:
            print("No ROMs found to organize based on selected criteria.")
            return

        organize_roms_by_system(all_rom_paths, output_dir)
        print("\nROM organization process finished.")
    except ReturnToMenu:
        print("\nReturning to Main Menu...")
        # No further action needed, the main loop will restart the menu


def show_current_extensions():
    print("\n--- Currently Supported ROM Extensions ---")
    default_extensions = [".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba"]
    print(f"Default extensions: {default_extensions}")
    print("These are used as a base if no other extensions are specified or interactively chosen.")
    print("You can add temporary extensions during a scan/organize operation via interactive selection.")


# --- Main Menu Loop (simplified) ---

def main_menu():
    while True:
        print("\n--- ROM Organizer Main Menu ---")
        print("1. Scan for Duplicates")
        print("2. Organize ROMs by System")
        print("3. Show Current Extensions")
        print("4. Menu (Show this menu again)") # Replaced Help with Menu
        print("5. Exit")

        choice = input("Enter your choice (1-5 or command name, 'menu' always works): ").strip().lower()

        if choice in ('1', 'scan'):
            run_scan_duplicates()
        elif choice in ('2', 'organize'):
            run_organize_roms()
        elif choice in ('3', 'show extensions', 'extensions'):
            show_current_extensions()
        elif choice in ('4', 'menu'): # No explicit function needed, just loop again
            pass # Just continue the loop, which will redraw the menu
        elif choice in ('5', 'exit', 'quit'):
            print("Exiting ROM Organizer. Goodbye!")
            sys.exit(0)
        else:
            print("Invalid choice. Please enter a number between 1 and 5, or a valid command name.")

# --- Entry Point ---
if __name__ == "__main__":
    # If the script is run with any CLI arguments, assume the user is trying
    # to use it in a specific, non-menu way (e.g., for scripting).
    # For now, we'll direct them to the menu if they provide args,
    # to simplify the current implementation that's fully menu-driven.
    if len(sys.argv) > 1:
        print("\nThis version is designed for interactive menu use.")
        print("Please run it without arguments to start the main menu.")
        print("Example: python your_script_name.py")
        sys.exit(1) # Exit if arguments are provided to prevent confusion
    else:
        main_menu()