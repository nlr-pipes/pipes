import os
import shutil
import re

# This script is located in the 'scripts' directory.
# We want to clean up migrations in the 'pipes' directory, which is a sibling to 'scripts'.
script_dir = os.path.dirname(os.path.realpath(__file__))
project_root = os.path.dirname(script_dir)
pipes_dir = os.path.join(project_root, 'pipes')

print(f"Scanning for migration files to clean up in: {pipes_dir}")

files_to_delete = []
dirs_to_delete = []

# Regex to match Django migration files like 0001_initial.py
migration_file_pattern = re.compile(r'^\d{4}_.*\.py$')

for root, dirs, files in os.walk(pipes_dir):
    if os.path.basename(root) == 'migrations':
        # Find files to delete
        for f in files:
            if migration_file_pattern.match(f):
                files_to_delete.append(os.path.join(root, f))

        # Find __pycache__ directories to delete
        if '__pycache__' in dirs:
            dirs_to_delete.append(os.path.join(root, '__pycache__'))

if not files_to_delete and not dirs_to_delete:
    print("\nNo migration files to clean up.")
    exit()

print("\nThe following files and directories will be deleted:")
for path in files_to_delete:
    print(f"  - {path}")
for path in dirs_to_delete:
    print(f"  - {path} (and its contents)")

try:
    confirm = input("\nAre you sure you want to proceed? [y/N] ")
except KeyboardInterrupt:
    confirm = 'n'
    print()

if confirm.lower() == 'y':
    print("\nStarting cleanup...")
    for file_path in files_to_delete:
        try:
            os.remove(file_path)
            print(f"  - Removed file: {file_path}")
        except OSError as e:
            print(f"  - Error removing file {file_path}: {e}")

    for dir_path in dirs_to_delete:
        try:
            shutil.rmtree(dir_path)
            print(f"  - Removed directory: {dir_path}")
        except OSError as e:
            print(f"  - Error removing directory {dir_path}: {e}")

    print("\nMigration cleanup complete.")
else:
    print("\nCleanup cancelled by user.")
