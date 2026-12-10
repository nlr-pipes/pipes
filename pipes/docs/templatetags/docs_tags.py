import re

from django import template
from django.utils.safestring import mark_safe

from pipes.docs.helpers.markdown_import import SlugCounter, heading_slug

register = template.Library()

HEADING_TAG = re.compile(r'<h([2-4])((?:\s[^>]*)?)>(.*?)</h\1>', re.S)
ID_ATTR = re.compile(r'\sid="([^"]*)"')


@register.filter(is_safe=True)
def heading_anchors(value):
    """Give every H2-H4 in rendered docs content an id and a hover link icon.

    ``/docs/roles-and-access/#managing-your-groups`` then jumps to the "Managing your
    groups" heading. Ids come from the heading text (see ``heading_slug``); repeats on
    one page get ``-2``, ``-3``…; a heading that already has an id keeps it. Applied at
    render time, so headings typed in the Wagtail editor get anchors too.
    """
    counter = SlugCounter()

    def add_anchor(match):
        level, attrs, inner = match.groups()
        existing = ID_ATTR.search(attrs)
        if existing:
            slug = existing.group(1)
            counter.claim(slug)
        else:
            slug = counter.claim(heading_slug(inner))
            attrs = f'{attrs} id="{slug}"'
        link = (f'<a class="heading-anchor" href="#{slug}" aria-label="Link to this section">'
                f'<i class="fa-solid fa-link" aria-hidden="true"></i></a>')
        return f'<h{level}{attrs}>{inner}{link}</h{level}>'

    return mark_safe(HEADING_TAG.sub(add_anchor, str(value)))
