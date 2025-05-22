import os
import shutil
import argparse
import hashlib
import sys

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

    for rom_path in rom_files:
        _, filename = os.path.split(rom_path)
        _, extension = os.path.splitext(filename)
        system = system_mapping.get(extension.lower())
        if system:
            system_dir = os.path.join(output_directory, system)
            os.makedirs(system_dir, exist_ok=True)
            destination_path = os.path.join(system_dir, filename)
            try:
                shutil.copy2(rom_path, destination_path) # copy2 preserves metadata
                print(f"Moved '{filename}' to '{system}'")
            except Exception as e:
                print(f"Error moving '{filename}': {e}")
        else:
            print(f"Could not determine system for '{filename}'")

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
        walker = [(directory, [], [f for f in os.listdir(directory) if os.path.isfile(os.path.join(directory, f))])]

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
                    indices_to_delete.sort(reverse=True)  # Delete from the end to avoid index issues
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
                elif choices: # If user entered something but it was invalid
                    continue
                else: # If user just pressed enter
                    break

# --- New Menu-Driven Functions ---

def get_input_directory_from_user():
    """Prompts the user for an input directory, defaulting to current."""
    default_dir = os.getcwd()
    while True:
        user_input = input(f"Enter ROMs directory (default: '{default_dir}', press Enter to use default): ").strip()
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
        return [".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba"] # Fallback to common defaults
    else:
        print("\nFound the following file extensions:")
        for i, ext in enumerate(found_extensions):
            print(f"  [{i+1}] {ext}")

        while True:
            choices_str = input("Enter numbers of extensions to INCLUDE (comma-separated, 'all' for all, 'none' to skip): ").lower()
            if choices_str == 'none':
                return [] # No extensions selected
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
        choice = input("Scan subdirectories recursively? (y/n, default: y): ").lower().strip()
        if choice in ('y', ''):
            return True
        elif choice == 'n':
            return False
        else:
            print("Invalid input. Please enter 'y' or 'n'.")


def run_scan_duplicates():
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
        handle_duplicates(duplicates) # Offer to delete
    else:
        print("\nSummary: No duplicate ROMs found.")

def run_organize_roms():
    print("\n--- Organize ROMs by System ---")
    input_dir = get_input_directory_from_user()
    output_dir = input(f"Enter output directory for organized ROMs (e.g., '{os.path.join(input_dir, 'Organized_ROMs')}'): ").strip()
    if not output_dir: # Simple default if user just presses enter
        output_dir = os.path.join(input_dir, 'Organized_ROMs')

    extensions_to_use = select_extensions_interactively(input_dir)
    recursive_scan = get_recursive_option_from_user()

    print(f"\nInitiating organization in '{input_dir}' to '{output_dir}'...")
    print(f"Using extensions: {extensions_to_use}")
    print(f"Recursive scan: {recursive_scan}")

    # First, find the ROMs
    roms_to_organize, _ = find_roms_with_hashes(input_dir, extensions_to_use, recursive_scan)[:2] # We only need the paths here
    # The find_roms_with_hashes returns duplicates and uniques.
    # We want ALL roms, so we'll flatten the lists:
    all_rom_paths = []
    for paths in roms_to_organize.values(): # Add paths from duplicates
        all_rom_paths.extend(paths)
    for path in uniques.values(): # Add paths from uniques
        all_rom_paths.append(path)

    if not all_rom_paths:
        print("No ROMs found to organize based on selected criteria.")
        return

    # Now organize them
    organize_roms_by_system(all_rom_paths, output_dir)
    print("\nROM organization complete!")


def show_current_extensions():
    print("\n--- Currently Supported ROM Extensions ---")
    # This will show the default list
    default_extensions = [".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba"]
    print(f"Default extensions: {default_extensions}")
    print("These are used if no other extensions are specified or interactively chosen.")
    print("You can add temporary extensions during a scan/organize operation via interactive selection.")

def show_help():
    print("\n--- Help / Usage ---")
    print("This ROM Organizer helps you manage your game ROM collection.")
    print("\nAvailable Commands:")
    print("  1. Scan for Duplicates: Finds identical ROM files based on content and allows deletion.")
    print("     - Arguments: Input Directory, File Types, Recursive Scan.")
    print("  2. Organize ROMs: Moves ROMs into system-specific folders.")
    print("     - Arguments: Input Directory, Output Directory, File Types, Recursive Scan.")
    print("  3. Show Current Extensions: Displays the default file types recognized as ROMs.")
    print("  4. Help: Displays this help message.")
    print("  5. Exit: Quits the application.")
    print("\nTo perform a command, enter its number (e.g., '1') or its name (e.g., 'scan').")
    print("Follow the prompts for arguments.")


# --- Main Menu Loop ---

def main_menu():
    while True:
        print("\n--- ROM Organizer Main Menu ---")
        print("1. Scan for Duplicates")
        print("2. Organize ROMs by System")
        print("3. Show Current Extensions")
        print("4. Help")
        print("5. Exit")

        choice = input("Enter your choice (1-5 or command name): ").strip().lower()

        if choice in ('1', 'scan'):
            run_scan_duplicates()
        elif choice in ('2', 'organize'):
            run_organize_roms()
        elif choice in ('3', 'show extensions', 'extensions'):
            show_current_extensions()
        elif choice in ('4', 'help'):
            show_help()
        elif choice in ('5', 'exit', 'quit'):
            print("Exiting ROM Organizer. Goodbye!")
            sys.exit(0)
        else:
            print("Invalid choice. Please enter a number between 1 and 5, or a valid command name.")

# --- Entry Point ---
if __name__ == "__main__":
    # If the script is run with any CLI arguments, assume the user is trying
    # to use it in the old, direct argparse way (e.g., for scripting).
    # If no arguments, then present the menu.
    if len(sys.argv) > 1:
        print("Detected CLI arguments. Running in direct command mode.")
        # Re-introduce a basic argparse for direct command handling if needed
        # Or, just error out for now and force menu
        print("For direct CLI arguments, please refer to the previous script version.")
        print("This version is designed for interactive menu use.")
        # If you still want direct CLI args, you'd integrate the full argparse here
        # similar to how it was before, but it complicates the menu.
        # For simplicity, let's just make it menu-driven.
        main_menu() # Always go to menu for now.
    else:
        main_menu()

'''
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Organize your ROM collection and manage duplicates.")

    # Make input_dir an optional argument with a default value
    parser.add_argument(
        "input_dir",
        nargs="?",  # Makes the argument optional (0 or 1 occurrences)
        default=os.getcwd(),  # Sets the default to the current working directory
        help="The directory containing your ROM files (defaults to the current directory).",
    )

    parser.add_argument(
        "--extensions",
        nargs="+",
        default=[".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba", ".gg"],
        help="List of ROM file extensions to look for (space-separated).",
    )

 # Group for extension management (mutually exclusive)
    extension_group = parser.add_mutually_exclusive_group()
    
  # Standard extensions argument
    extension_group.add_argument(
        "--extensions",
        nargs="+",
        default=[".zip", ".smc", ".sfc", ".nes", ".gb", ".gbc", ".gba"],
        help="List of ROM file extensions to look for (space-separated, e.g., --extensions .nes .sfc).",
    )
   # Interactive extension selection
    extension_group.add_argument(
        "--select-extensions",
        action="store_true",
        help="Interactively select which file types to include from those found in the input directory.",
    )

    # Argument to add extensions to the current list
    parser.add_argument(
        "--add-extension",
        nargs="+",
        default=[],
        help="Add one or more file extensions to the list of supported types (e.g., --add-extension .nds .iso).",
    )

  # Argument to show current extensions
    parser.add_argument(
        "--show-extensions",
        action="store_true",
        help="Display the currently supported ROM file extensions and exit.",
    )

   # Recursion control
    parser.add_argument(
        "--recursive",
        action="store_true",
        default=True, # Default to recursive
        help="Scan subdirectories recursively (default: True).",
    )
    parser.add_argument(
        "--no-recursive",
        dest="recursive", # Store result in 'recursive' attribute
        action="store_false", # If present, set recursive to False
        help="Scan only the specified input directory, not subdirectories.",
    )

# Argument to just list duplicates without interaction
    parser.add_argument(
        "--list-dupes",
        action="store_true",
        help="Only list duplicate ROMs without prompting for deletion.",
    )
        
    args = parser.parse_args()

    # --- Feature Logic Order ---

    # 1. Handle --show-extensions first, as it's an informational-only flag
    if args.show_extensions:
        # If user explicitly defined --extensions, use that. Otherwise, use default.
        # If --select-extensions was used, args.extensions will be updated later.
        # For --show-extensions, we just want the initial set.
        initial_extensions_to_show = parser.parse_args(['--extensions'] if 'extensions' in args else []).extensions
        print(f"Currently supported ROM extensions: {initial_extensions_to_show}")
        print(f"You can add more with --add-extension or interactively select with --select-extensions.")
        import sys
        sys.exit(0) # Exit after displaying

    # 2. Handle --select-extensions to allow interactive selection
    if args.select_extensions:
        found_extensions = find_all_extensions_in_dir(args.input_dir)
        if not found_extensions:
            print("No files with extensions found in the directory to select from. Using default/added extensions.")
            # If no extensions found, proceed with default/added list
        else:
            print("\nFound the following file extensions:")
            for i, ext in enumerate(found_extensions):
                print(f"  [{i+1}] {ext}")

            while True:
                choices_str = input("Enter numbers of extensions to INCLUDE (comma-separated, 'all' for all, 'none' to skip): ").lower()
                if choices_str == 'none':
                    args.extensions = []
                    break
                elif choices_str == 'all':
                    args.extensions = found_extensions
                    break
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
                        args.extensions = selected_extensions
                        print(f"Selected extensions: {args.extensions}")
                        break

    # 3. Apply --add-extension if provided
    if args.add_extension:
        combined_extensions = set(args.extensions) # Start with current extensions (default or selected)
        combined_extensions.update(ext.lower() for ext in args.add_extension)
        args.extensions = list(combined_extensions)
        print(f"Including added extensions. Final active extensions: {args.extensions}")

    # Display final list of extensions being used for the scan
    print(f"Scanning directory: '{args.input_dir}'")
    print(f"Using extensions: {args.extensions}")
    print(f"Recursive scan: {args.recursive}")

    # Now, find ROMs based on the determined parameters
    duplicates, uniques = find_roms_with_hashes(args.input_dir, args.extensions, recursive=args.recursive)

    # Display total number of duplicates
    total_duplicate_sets = len(duplicates)
    total_duplicate_files = sum(len(paths) for paths in duplicates.values())
    if total_duplicate_sets > 0:
        print(f"\nSummary: Found {total_duplicate_sets} sets of duplicate ROMs, totaling {total_duplicate_files} duplicate files.")
    else:
        print("\nSummary: No duplicate ROMs found.")

    # Handle duplicates based on --list-dupes or interactive
    if duplicates:
        if args.list_dupes:
            print("\nDuplicate ROMs (list only):")
            for hash_value, paths in duplicates.items():
                print(f"\nHash: {hash_value}")
                for path in paths:
                    print(f"- {path}")
        else:
            handle_duplicates(duplicates)
    else:
        print("No duplicate ROMs found for management.")
        '''

    # You can add the organizing logic here or in a separate function
    # if the user wants to organize after handling duplicates.