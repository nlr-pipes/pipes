from django import template
from django.utils.html import format_html

register = template.Library()

# The one place that colours an impact severity (ADR 0038 §6).
SEVERITY_COLOURS = {
    'info': '#626D72',
    'warning': '#F5A623',
    'conflict': '#DC3545',
}


@register.simple_tag
def impact_badge(severity):
    """A coloured badge carrying the severity word; an unknown severity gets the info colour."""
    colour = SEVERITY_COLOURS.get(severity, SEVERITY_COLOURS['info'])
    return format_html(
        '<span class="badge" style="font-size:0.65rem;background-color:{};">{}</span>',
        colour, severity,
    )
