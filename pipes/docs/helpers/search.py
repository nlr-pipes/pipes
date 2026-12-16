"""Search over the documentation pages: page text, keyword ranking and `search_pages`.

The pages keep their body in a `ContentBlock` StreamField, which Wagtail's own search does not
index, so the blocks are flattened here. Documentation is a few dozen pages, so ranking them in
Python is cheap and needs no index. Used by the docs search page and by the AI assistant.
"""
import re

from django.utils.html import strip_tags

_STOPWORDS = frozenset(
    'a an and are as at be by can do does for from how i in is it me my of on or the to what when '
    'where which who why with you your we our this that there their about into should would could '
    'please pipes'.split()
)

SNIPPET_CHARS = 350


def _html_text(html):
    """Readable text from rich-text HTML: block ends and list items become line breaks."""
    html = re.sub(r'</(p|div|li|h[1-6]|tr)>|<br\s*/?>', '\n', str(html or ''), flags=re.I)
    html = re.sub(r'<li[^>]*>', '- ', html, flags=re.I)
    lines = (re.sub(r'[ \t]+', ' ', line).strip() for line in strip_tags(html).splitlines())
    return '\n'.join(line for line in lines if line)


def _table_text(value):
    rows = (value or {}).get('data') or []
    return '\n'.join(' | '.join(str(cell or '') for cell in row) for row in rows)


def sections(page):
    """The page body as [(heading, text)] in order; text before the first heading has heading ''."""
    result = [['', []]]
    for block in page.content:
        kind, value = block.block_type, block.value
        if kind == 'heading':
            result.append([value.get('text', ''), []])
        elif kind == 'richtext':
            result[-1][1].append(_html_text(value.source))
        elif kind == 'callout':
            result[-1][1].append(f"{str(value.get('type', 'note')).title()}: {_html_text(value.get('body').source)}")
        elif kind == 'code':
            result[-1][1].append(str(value.get('code', '')))
        elif kind == 'command':
            result[-1][1].append(str(value.get('command', '')))
        elif kind == 'table':
            result[-1][1].append(_table_text(value))
        elif kind == 'image' and value.get('caption'):
            result[-1][1].append(str(value.get('caption')))
    return [(heading, '\n'.join(t for t in texts if t)) for heading, texts in result]


def page_text(page):
    """The whole page as readable text with `## ` headings."""
    parts = []
    for heading, text in sections(page):
        if heading:
            parts.append(f'## {heading}')
        if text:
            parts.append(text)
    return '\n'.join(parts)


def terms(query):
    """Lower-case search words of a question, without filler words."""
    words = re.findall(r"[a-z0-9_]+", str(query or '').lower())
    return [w for w in dict.fromkeys(words) if w not in _STOPWORDS and len(w) > 1]


def _count(text, term):
    return len(re.findall(r'\b' + re.escape(term), text.lower()))


def rank(page, words):
    """(score, best snippet) of a page for `words`; score 0 means no match.

    A word in the title counts most, then one in a heading, then one in the text."""
    score = sum(5 * _count(page.title, w) for w in words)
    best, best_score = '', 0
    for heading, text in sections(page):
        section_score = sum(3 * _count(heading, w) + _count(text, w) for w in words)
        score += section_score
        if section_score > best_score:
            best_score = section_score
            best = (f'{heading}: ' if heading else '') + ' '.join(text.split())
    if len(best) > SNIPPET_CHARS:
        best = best[:SNIPPET_CHARS].rstrip() + '…'
    return score, best


def readable_pages():
    """Live documentation pages with no view restriction (those with a body), as specific pages."""
    from pipes.docs.models import FullDoc, HomeDoc, SideDoc

    return [
        page
        for model in (FullDoc, HomeDoc, SideDoc)
        for page in model.objects.live().public()
        if page.url
    ]


def search_pages(query):
    """[(page, snippet)] of the readable pages that match `query`, best match first."""
    words = terms(query)
    if not words:
        return []
    scored = []
    for page in readable_pages():
        score, snippet = rank(page, words)
        if score:
            scored.append((score, page.title, page, snippet))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [(page, snippet) for _, _, page, snippet in scored]
