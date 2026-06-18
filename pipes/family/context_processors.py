from pipes.family.models import Family


def active_family_context(request):
    if not request.user.is_authenticated:
        return {}
    name = request.session.get('active_family', 'default')
    try:
        family = Family.objects.get(name=name)
    except Family.DoesNotExist:
        family = Family.objects.get(name='default')
    return {
        'active_family': family,
        'all_families': Family.objects.all().order_by('display_name'),
    }
