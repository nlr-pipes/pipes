"""Dry run of the shared-item split (ADR 0029 §13): prints the report, writes nothing."""
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

from pipes.catalog.helpers.legacy_migration import MigrationReport, migrate_shared_items

TARGET = ('catalog', '0011_catalogitem_per_catalog_fields')
NOT_AT_0011 = 'Apply migrations up to catalog 0011 first: manage.py migrate catalog 0011'


class _DryRunRollback(Exception):
    pass


class Command(BaseCommand):
    help = ('Dry run of catalog migration 0012 (split shared catalog items). '
            'Requires the catalog app at exactly 0011; rolls back every write.')

    def handle(self, *args, **options):
        loader = MigrationExecutor(connection).loader
        applied = {name for app, name in loader.applied_migrations if app == 'catalog'}
        allowed = {name for app, name in loader.graph.forwards_plan(TARGET) if app == 'catalog'}
        if TARGET[1] not in applied or not applied <= allowed:
            raise CommandError(NOT_AT_0011)

        apps = loader.project_state(TARGET).apps
        report = MigrationReport()
        try:
            with transaction.atomic():
                migrate_shared_items(apps, report)
                raise _DryRunRollback
        except _DryRunRollback:
            pass

        for line in report.lines():
            self.stdout.write(line)
        self.stdout.write('Dry run: no changes were written.')
