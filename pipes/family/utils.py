import importlib

from pipes.family.models import Family, FamilyKind


def get_validator_class(family):
    entry = Family.objects.get(name=family)
    module_path, class_name = entry.validator.rsplit('.', 1)
    return getattr(importlib.import_module(module_path), class_name)


def get_kind_label(family, kind, plural=False):
    obj = FamilyKind.objects.filter(family=family, kind=kind).first()
    if not obj:
        return kind.replace('_', ' ').title()
    return obj.label_plural if plural and obj.label_plural else obj.label
