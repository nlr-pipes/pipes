import json
import os

from django.core.management.base import BaseCommand

from pipes.family.models import Family, FamilyKind


class Command(BaseCommand):
    help = 'Sync Family and FamilyKind rows from registry.json files'

    def _line(self, prefix, name, status, detail='', success=False, warning=False):
        label = f"{prefix}{name}"
        arrow = f"{label:<30}→  {status}"
        if detail:
            arrow += f" ({detail})"
        if success:
            self.stdout.write(self.style.SUCCESS(arrow))
        elif warning:
            self.stdout.write(self.style.WARNING(arrow))
        else:
            self.stdout.write(arrow)

    def handle(self, *args, **options):
        registry_path = os.path.join(
            os.path.dirname(
                os.path.dirname(
                    os.path.dirname(os.path.abspath(__file__))
                )
            ),
            'contrib',
            'registry.json',
        )
        total_families = total_kinds = 0

        with open(registry_path) as f:
            try:
                entries = json.load(f)
            except json.JSONDecodeError:
                self.stdout.write(self.style.ERROR('registry.json: invalid JSON'))
                return

        for data in entries:
            if 'name' not in data:
                continue

            family_name = data['name']
            family_defaults = {
                'display_name': data.get('display_name') or '',
                'validator':    data.get('validator') or '',
                'version':      data.get('version') or '',
            }

            try:
                family = Family.objects.get(name=family_name)
                changed = [k for k, v in family_defaults.items() if getattr(family, k) != v]
                if changed:
                    for k, v in family_defaults.items():
                        setattr(family, k, v)
                    family.save()
                    self._line('family ', family_name, 'updated', ', '.join(changed), success=True)
                else:
                    self._line('family ', family_name, 'ok')
            except Family.DoesNotExist:
                family = Family.objects.create(name=family_name, **family_defaults)
                self._line('family ', family_name, 'created', success=True)
            total_families += 1

            for kind_data in data.get('kinds', []):
                kind = kind_data['kind']
                kind_defaults = {
                    'label':        kind_data.get('label') or '',
                    'label_plural': kind_data.get('label_plural') or '',
                }
                try:
                    fk = FamilyKind.objects.get(family=family, kind=kind)
                    changed = [k for k, v in kind_defaults.items() if getattr(fk, k) != v]
                    if changed:
                        for k, v in kind_defaults.items():
                            setattr(fk, k, v)
                        fk.save()
                        self._line('  kind ', kind, 'updated', ', '.join(changed), success=True)
                    else:
                        self._line('  kind ', kind, 'ok')
                except FamilyKind.DoesNotExist:
                    FamilyKind.objects.create(family=family, kind=kind, **kind_defaults)
                    self._line('  kind ', kind, 'created', success=True)
                total_kinds += 1

        self.stdout.write(self.style.SUCCESS(
            f"Synced {total_families} familie(s), {total_kinds} kind(s)."
        ))
