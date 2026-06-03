import json
import os

from django.core.management.base import BaseCommand

from pipes.family.models import FamilyValidator


class Command(BaseCommand):
    help = 'Sync FamilyValidator rows from registry.json files'

    def handle(self, *args, **options):
        family_contrib_dir = os.path.join(
            os.path.dirname(              # pipes/registry/
                os.path.dirname(          # pipes/registry/management/
                    os.path.dirname(      # pipes/registry/management/commands/
                        os.path.abspath(__file__)
                    )
                )
            ),
            'contrib',
        )
        for entry_name in os.listdir(family_contrib_dir):
            entry_path = os.path.join(family_contrib_dir, entry_name)
            json_path = os.path.join(entry_path, 'registry.json')
            if not os.path.isdir(entry_path) or not os.path.isfile(json_path):
                continue
            with open(json_path) as f:
                try:
                    data = json.load(f)
                except json.JSONDecodeError:
                    self.stdout.write(f"  skipped (invalid JSON): {entry_name}")
                    continue
            if 'family' not in data:
                continue
            FamilyValidator.objects.update_or_create(
                family=data['family'],
                defaults={
                    'display_name': data.get('display_name', data['family']),
                    'python_path': data.get('python_path', ''),
                    'is_builtin': data.get('is_builtin', False),
                    'version': data.get('version', ''),
                    'entities': data.get('entities', []),
                },
            )
            self.stdout.write(f"  synced: {data['family']}")
