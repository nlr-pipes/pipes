from django import template
from django.utils.html import format_html

from pipes.domain.helpers.entity_view import link_target

register = template.Library()


@register.filter
def entity_text(text):
    """A display value: a single http(s) URL becomes a link, anything else stays (auto-escaped) text."""
    href = link_target(text)
    if not href:
        return text
    return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', href, href)
