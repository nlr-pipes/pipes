"""
Script to create ConfigRecord entries in the database.

Usage (from the project root, inside the Docker container):
    docker compose exec app python scripts/create_config_records.py \
        --file pipes/configloader/tests/data/test-project.toml \
        --name "My Config" \
        --username admin

Or create multiple records at once by passing --file multiple times:
    docker compose exec app python scripts/create_config_records.py \
        --file config1.toml \
        --file config2.json \
        --username admin

Options:
    --file      Path to a TOML, JSON, or YAML config file (required, repeatable)
    --name      Name for the config record (defaults to the filename without extension)
    --username  Username of the user to set as created_by (optional)
    --status    DRAFT or SUBMITTED (default: DRAFT)
    --dry-run   Print what would be created without saving
"""

import argparse
import os
import sys

# Add the project root to sys.path so Django can be found
script_dir = os.path.dirname(os.path.realpath(__file__))
project_root = os.path.dirname(script_dir)
sys.path.insert(0, project_root)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pipes.settings.local')

import django
django.setup()

from django.contrib.auth.models import User
from pipes.configloader.models import ConfigRecord


FORMAT_MAP = {
    '.toml': 'TOML',
    '.json': 'JSON',
    '.yaml': 'YAML',
    '.yml': 'YAML',
}


def detect_format(file_path):
    _, ext = os.path.splitext(file_path.lower())
    fmt = FORMAT_MAP.get(ext)
    if not fmt:
        print(f"Error: unsupported file extension '{ext}'. Use .toml, .json, .yaml, or .yml.")
        sys.exit(1)
    return fmt


def create_record(file_path, name, username, status, dry_run):
    if not os.path.exists(file_path):
        print(f"Error: file not found: {file_path}")
        sys.exit(1)

    with open(file_path, 'r') as f:
        raw_data = f.read()

    fmt = detect_format(file_path)

    if not name:
        name = os.path.splitext(os.path.basename(file_path))[0]

    user = None
    if username:
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            print(f"Error: user '{username}' not found.")
            sys.exit(1)

    if dry_run:
        print(f"[dry-run] Would create ConfigRecord:")
        print(f"  name     : {name}")
        print(f"  format   : {fmt}")
        print(f"  status   : {status}")
        print(f"  created_by: {username or '(none)'}")
        print(f"  file     : {file_path}")
        print(f"  data     : {len(raw_data)} chars")
        return

    record = ConfigRecord.objects.create(
        name=name,
        data=raw_data,
        format=fmt,
        status=status,
        created_by=user,
        updated_by=user,
    )
    print(f"Created ConfigRecord id={record.pk} name='{record.name}' format={record.format} status={record.status}")


def main():
    parser = argparse.ArgumentParser(description='Create ConfigRecord entries.')
    parser.add_argument('--file', action='append', required=True, metavar='PATH',
                        help='Path to a TOML/JSON/YAML config file (repeatable)')
    parser.add_argument('--name', default=None,
                        help='Name for the config record (defaults to filename)')
    parser.add_argument('--username', default=None,
                        help='Username to set as created_by')
    parser.add_argument('--status', default='DRAFT', choices=['DRAFT', 'SUBMITTED'],
                        help='Status of the config record (default: DRAFT)')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print what would be created without saving')
    args = parser.parse_args()

    for file_path in args.file:
        name = args.name if len(args.file) == 1 else None
        create_record(
            file_path=file_path,
            name=name,
            username=args.username,
            status=args.status,
            dry_run=args.dry_run,
        )


if __name__ == '__main__':
    main()
