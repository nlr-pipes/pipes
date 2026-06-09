from django.core.management.base import BaseCommand
from pipes.access.models import AccessRole


class Command(BaseCommand):
    help = "Sync PIPES default access roles"

    def _line(self, name, status, detail='', success=False):
        label = f"role  {name}"
        arrow = f"{label:<30}→  {status}"
        if detail:
            arrow += f" ({detail})"
        if success:
            self.stdout.write(self.style.SUCCESS(arrow))
        else:
            self.stdout.write(arrow)

    def handle(self, *args, **options):
        roles = [
            ("Viewer",      1),
            ("Contributor", 2),
            ("Editor",      3),
            ("Admin",       4),
        ]
        for name, level in roles:
            role, created = AccessRole.objects.get_or_create(name=name, defaults={"level": level})
            if created:
                self._line(name, 'created', f"level {level}", success=True)
            elif role.level != level:
                role.level = level
                role.save()
                self._line(name, 'updated', f"level → {level}", success=True)
            else:
                self._line(name, 'ok')
        self.stdout.write(self.style.SUCCESS(f"Synced {len(roles)} role(s)."))
