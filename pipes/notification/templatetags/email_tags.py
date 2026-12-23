"""Email-safe rendering of nested metadata values (ADR 0042).

The web pages render metadata with `pipes_tags.nested_value`, which relies on
Bootstrap classes and `rem` sizes. An email client has no stylesheet, so this
module renders the same shapes (scalars, lists, dicts, lists of dicts) as
nested tables with inline styles only, in one font family and one font size.
"""
from django import template
from django.conf import settings
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from pipes.home.templatetags.pipes_tags import pretty_key

register = template.Library()

# Bounds recursion so a pathological metadata value cannot blow the stack.
_MAX_DEPTH = 6

# Set on every cell: Outlook does not inherit fonts from <body> into tables.
FONT = 'font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.45;color:#212529;'
_MUTED = 'color:#6c757d;'
_LINK = 'color:#0079C2;text-decoration:none;'
_KEY_CELL = (
    FONT + 'font-weight:600;color:#495057;width:150px;padding:4px 8px 4px 0;'
    'vertical-align:top;border-bottom:1px solid #e9ecef;'
)
_VALUE_CELL = FONT + 'padding:4px 0;vertical-align:top;border-bottom:1px solid #e9ecef;'
_ITEM_BOX = 'width:100%;border-collapse:collapse;background-color:#f8f9fa;border:1px solid #dee2e6;margin:0 0 6px 0;'
_ITEM_CELL = FONT + 'padding:6px 8px;'
_TABLE = 'width:100%;border-collapse:collapse;'


def _is_scalar(value):
    return not isinstance(value, (dict, list, tuple))


def _blank(value):
    return value is None or value == '' or value == [] or value == {}


def _scalar(value):
    if _blank(value):
        return f'<span style="{_MUTED}">—</span>'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    text = escape(value)
    if isinstance(value, str) and value.startswith(('http://', 'https://')):
        return f'<a href="{text}" style="{_LINK}">{text}</a>'
    return str(text)


def _scalar_list(items):
    lis = ''.join(f'<li style="{FONT}">{_scalar(item)}</li>' for item in items)
    return f'<ul style="margin:0;padding-left:18px;">{lis}</ul>'


def _dict(data, depth):
    rows = ''
    for key, value in data.items():
        if _blank(value):
            continue
        rows += (
            f'<tr><td style="{_KEY_CELL}">{escape(pretty_key(key))}</td>'
            f'<td style="{_VALUE_CELL}">{_value(value, depth + 1)}</td></tr>'
        )
    if not rows:
        return f'<span style="{_MUTED}">—</span>'
    return f'<table role="presentation" cellpadding="0" cellspacing="0" style="{_TABLE}">{rows}</table>'


def _item_title(item, idx):
    """Title and remaining fields of one list item; mirrors the web rendering."""
    if item.get('name'):
        return item['name'], {k: v for k, v in item.items() if k != 'name'}
    if item.get('first_name') or item.get('last_name'):
        title = ' '.join(filter(None, [item.get('first_name'), item.get('last_name')]))
        return title, {k: v for k, v in item.items() if k not in ('first_name', 'last_name')}
    return f'Item {idx}', item


def _dict_list(items, depth):
    boxes = ''
    for idx, item in enumerate(items, start=1):
        title, body = _item_title(item, idx)
        boxes += (
            f'<table role="presentation" cellpadding="0" cellspacing="0" style="{_ITEM_BOX}">'
            f'<tr><td style="{_ITEM_CELL}font-weight:600;">{escape(title)}</td></tr>'
            f'<tr><td style="{_ITEM_CELL}padding-top:0;">{_dict(body, depth + 1)}</td></tr>'
            '</table>'
        )
    return boxes


def _value(value, depth=0):
    if depth > _MAX_DEPTH:
        return str(escape(str(value)))
    if isinstance(value, dict):
        return _dict(value, depth)
    if isinstance(value, (list, tuple)):
        if not value:
            return f'<span style="{_MUTED}">—</span>'
        if all(isinstance(item, dict) for item in value):
            return _dict_list(value, depth)
        if all(_is_scalar(item) for item in value):
            return _scalar_list(value)
        return ''.join(f'<div style="margin-bottom:4px;">{_value(item, depth + 1)}</div>' for item in value)
    return _scalar(value)


@register.filter(name='email_value')
def email_value(value):
    """Render a nested JSON-ish metadata value as email-safe HTML (inline styles, tables)."""
    return mark_safe(_value(value))


@register.filter(name='rows_dict')
def rows_dict(rows):
    """A metadata section's `(key, value)` rows as a dict, ready for `email_value`."""
    return dict(rows)


def _auto_sentence():
    """The one sentence every email ends with: automatic, do not reply, who to contact."""
    team = (getattr(settings, 'PIPES_TEAM_EMAIL', '') or '').strip()
    contact = f'the PIPES Team at {team}' if team else 'the PIPES Team'
    return (f'This is an automatic email from PIPES. Please do not reply to it. '
            f'If you have any questions, contact {contact}.')


@register.simple_tag
def auto_note_text():
    """The automatic-email note of a plain-text email, set off from the sign-off by a rule."""
    return '-' * 40 + '\n' + _auto_sentence()


@register.simple_tag
def auto_note_html():
    """The automatic-email note of an HTML email: its own grey band, smaller type, inline styles only."""
    return format_html(
        '<div style="background-color:#f8f9fa; border-top:1px solid #dee2e6; padding:10px 24px; '
        'font-family:Arial,Helvetica,sans-serif; font-size:10px; line-height:1.5; color:#6c757d;">{}</div>',
        _auto_sentence())
