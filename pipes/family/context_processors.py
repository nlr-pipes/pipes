from pipes.family.models import Family


def active_family_context(request):
    if not request.user.is_authenticated:
        return {}
    name = request.session.get('active_family', 'default')
    family = (
        Family.objects.filter(name=name).first()
        or Family.objects.filter(name='default').first()
        or Family.objects.order_by('name').first()
    )
    if family is None:
        return {}
    return {
        'active_family': family,
        'all_families': Family.objects.all().order_by('display_name'),
    }
