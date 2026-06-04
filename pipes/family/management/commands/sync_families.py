import json
import os

from django.core.management.base import BaseCommand

from pipes.family.models import Family, FamilyKind


class Command(BaseCommand):
    help = 'Sync Family and FamilyKind rows from registry.json files'

    def handle(self, *args, **options):
        contrib_dir = os.path.join(
            os.path.dirname(          # pipes/family/
                os.path.dirname(      # pipes/family/management/
                    os.path.dirname(  # pipes/family/management/commands/
                        os.path.abspath(__file__)
                    )
                )
            ),
            'contrib',
        )
        for entry_name in sorted(os.listdir(contrib_dir)):
            entry_path = os.path.join(contrib_dir, entry_name)
            json_path = os.path.join(entry_path, 'registry.json')
            if not os.path.isdir(entry_path) or not os.path.isfile(json_path):
                continue
            with open(json_path) as f:
                try:
                    data = json.load(f)
                except json.JSONDecodeError:
                    self.stdout.write(f"  skipped (invalid JSON): {entry_name}")
                    continue
            if 'name' not in data:
                continue
            family, _ = Family.objects.update_or_create(
                name=data['name'],
                defaults={
                    'display_name': data.get('display_name') or '',
                    'validator':    data.get('validator') or '',
                    'version':      data.get('version') or '',
                },
            )
            for kind_data in data.get('kinds', []):
                FamilyKind.objects.update_or_create(
                    family=family,
                    kind=kind_data['kind'],
                    defaults={
                        'label':        kind_data.get('label') or '',
                        'label_plural': kind_data.get('label_plural') or '',
                    },
                )
            self.stdout.write(f"  synced: {data['name']}")
