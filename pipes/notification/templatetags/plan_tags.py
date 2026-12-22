from django import template

from pipes.notification.helpers.plan import ticked

register = template.Library()


@register.filter
def is_ticked(group, mode):
    return ticked(group, mode)
