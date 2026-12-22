from django import template

from pipes.notification.helpers.plan import ticked

register = template.Library()


@register.simple_tag
def recipient_value(group, address):
    return group.token(address)


@register.filter
def is_ticked(group, mode):
    return ticked(group, mode)
