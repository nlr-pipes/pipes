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
            ("Viewer",      1, "Read-only access to resources and their contents."),
            ("Contributor", 2, "Limited write access. Cannot delete resources."),
            ("Editor",      3, "Full write access including delete. Cannot manage group membership."),
            ("Curator",     4, "Catalog curation only. May change a catalog item's curation status wherever this role is held in a group bound to that catalog or catalog group."),
            ("Admin",       5, "Full write access plus group management: add/remove members, change roles, delete group."),
        ]
        for name, level, description in roles:
            role, created = AccessRole.objects.get_or_create(name=name, defaults={"level": level, "description": description})
            if created:
                self._line(name, 'created', f"level {level}", success=True)
            else:
                changed = []
                if role.level != level:
                    role.level = level
                    changed.append(f"level → {level}")
                if role.description != description:
                    role.description = description
                    changed.append("description updated")
                if changed:
                    role.save()
                    self._line(name, 'updated', ', '.join(changed), success=True)
                else:
                    self._line(name, 'ok')
        self.stdout.write(self.style.SUCCESS(f"Synced {len(roles)} role(s)."))
