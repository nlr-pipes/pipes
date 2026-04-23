
from django.core.management.base import BaseCommand
from pipes.permission.models import AccessRole


class Command(BaseCommand):
    help = "Create PIPES default access roles"

    def handle(self, *args, **options):
        roles = [
            ("Viewer", 1),
            ("Contributor", 2),
            ("Editor", 3),
            ("Admin", 4),
            ("Owner", 5),
        ]
        for name, level in roles:
            role, created = AccessRole.objects.get_or_create(name=name, defaults={"level": level})
            if created:
                self.stdout.write(self.style.SUCCESS(f"Created role {name}"))
            else:
                # update level if changed
                if role.level != level:
                    role.level = level
                    role.save()
                    self.stdout.write(self.style.WARNING(f"Updated level for role {name} to {level}"))
        self.stdout.write(self.style.SUCCESS("Roles seeding done."))
