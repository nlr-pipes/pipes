"""Parse the Markdown sources in ``docs/wagtail/`` into Wagtail ``ContentBlock`` data.

The sources follow a fixed layout (see ``docs/wagtail/README.md``): a setup header of
``- **Key:** value`` lines, a ``---`` line, then the page body. Only the Markdown the
docs use is supported: ``##``-``####`` headings, paragraphs, nested ``-``/``1.`` lists,
pipe tables, fenced code, ``> [!INFO|TIP|WARNING|DANGER]`` callouts, and inline
``**bold**``, ``*italic*``, ``code`` and ``[links](url)``. A link to another docs page is
written ``[text](doc:<slug>)``, or ``[text](doc:<slug>#<section>)`` for one of its headings;
see :func:`resolve_doc_links` and :func:`heading_slug`.

Headings, paragraphs and lists merge into one Rich Text block, because the docs' rich
text editor supports H2-H4 and its CSS sizes headings for the narrow side panel.

This module has no Django imports; ``pipes/docs/management/commands/load_docs.py``
turns its output into Wagtail pages.
"""
import html
import re
from pathlib import Path

ITALIC = re.compile(r'(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?![\*\w])')
LIST_ITEM = re.compile(r'^(\s*)(?:([-*])|(\d+)\.)\s+(.*)$')
CALLOUT = re.compile(r'^>\s*\[!(INFO|TIP|WARNING|DANGER)\]\s*$')
HEADING = re.compile(r'^(#{2,4})\s+(.*)$')
SAFE_URL = re.compile(r'^(?:https?://|mailto:|/|#|doc:)', re.IGNORECASE)
DOC_LINK = re.compile(r'<a href="doc:([a-z0-9-]+)(?:#([a-z0-9-]+))?">(.*?)</a>')
HEADING_HTML = re.compile(r'<h[2-4][^>]*>(.*?)</h[2-4]>', re.S)


def heading_slug(text):
    """The anchor id for a heading: its text, lowercased, punctuation dropped, spaces to dashes.

    ``"Managing your groups"`` → ``managing-your-groups``; ``"Step 1 — Edit"`` → ``step-1-edit``.
    The docs page templates (``heading_anchors`` filter) and ``load_docs`` both use this, so a
    ``doc:<slug>#<section>`` link and the rendered heading id always agree.
    """
    text = html.unescape(re.sub(r'<[^>]+>', '', text)).lower()
    text = re.sub(r'[^\w\s-]', '', text)
    return re.sub(r'[\s_-]+', '-', text).strip('-') or 'section'


class SlugCounter:
    """Hands out unique heading slugs within one page: repeats get ``-2``, ``-3``…"""

    def __init__(self):
        self.seen = {}

    def claim(self, slug):
        count = self.seen.get(slug, 0)
        self.seen[slug] = count + 1
        return slug if count == 0 else f'{slug}-{count + 1}'


def heading_anchors(blocks):
    """The set of heading anchor ids a page built from ``blocks`` will have, in render order."""
    counter = SlugCounter()
    anchors = []
    for block in blocks:
        if block['type'] == 'richtext':
            anchors += [counter.claim(heading_slug(h)) for h in HEADING_HTML.findall(block['html'])]
    return set(anchors)


def _link(m):
    """Render [text](url) as a link, or as plain text when the URL scheme isn't safe.

    ``doc:<slug>`` links point at another docs page by slug; they stay as
    ``<a href="doc:slug">`` until :func:`resolve_doc_links` rewrites them.
    """
    text, url = m.group(1), html.unescape(m.group(2))
    if not SAFE_URL.match(url):
        return text
    return f'<a href="{html.escape(url, quote=True)}">{text}</a>'


def resolve_doc_links(html_text, resolve):
    """Rewrite ``<a href="doc:slug">`` and ``<a href="doc:slug#section">`` links.

    ``resolve(slug, section)`` (``section`` is ``None`` without a ``#``) returns the
    replacement attributes, for example ``'linktype="page" id="12"'`` (Wagtail internal
    link) or ``'href="/docs/slug/#section"'``, or ``None`` to drop the link and keep its text.
    """
    def sub(m):
        attrs = resolve(m.group(1), m.group(2))
        return f'<a {attrs}>{m.group(3)}</a>' if attrs else m.group(3)
    return DOC_LINK.sub(sub, html_text)

# Fenced-code languages mapped onto WAGTAIL_CODE_BLOCK_LANGUAGES values.
CODE_LANGUAGES = {'': 'plaintext', 'text': 'plaintext', 'sh': 'bash', 'yml': 'yaml'}


def inline(text, code_tags=True):
    """Escape HTML, then apply **bold**, *italic*, `code` and [links](url).

    With ``code_tags=False`` inline code becomes plain text, matching what the
    Wagtail rich text editor (which has no inline-code feature) would keep.
    """
    text = text.replace('\\*', '\x00')
    codes = []

    def stash_code(m):
        codes.append(m.group(1))
        return f'\x01{len(codes) - 1}\x01'

    text = re.sub(r'`([^`]+)`', stash_code, text)
    text = html.escape(text, quote=False)
    text = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', _link, text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = ITALIC.sub(r'<i>\1</i>', text)

    def restore_code(m):
        code = html.escape(codes[int(m.group(1))], quote=False)
        return f'<code>{code}</code>' if code_tags else code

    text = re.sub(r'\x01(\d+)\x01', restore_code, text)
    return text.replace('\x00', '*')


def plain(text):
    """Strip inline Markdown (Wagtail table cells are plain text)."""
    text = text.replace('\\*', '\x00')
    text = re.sub(r'`([^`]+)`', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = ITALIC.sub(r'\1', text)
    return text.replace('\x00', '*').strip()


def render_list(lines, code_tags=True):
    """Render consecutive list lines (nesting by indentation) to HTML."""
    items = []
    for line in lines:
        m = LIST_ITEM.match(line)
        if m:
            items.append([len(m.group(1)), 'ul' if m.group(2) else 'ol', m.group(4)])
        elif items:
            items[-1][2] += ' ' + line.strip()

    out, stack = [], []  # stack of (indent, tag)
    for indent, tag, text in items:
        while stack and indent < stack[-1][0]:
            out.append(f'</li></{stack.pop()[1]}>')
        if stack and indent == stack[-1][0]:
            if tag != stack[-1][1]:
                out.append(f'</li></{stack.pop()[1]}>')
                out.append(f'<{tag}>')
                stack.append((indent, tag))
            else:
                out.append('</li>')
        else:
            out.append(f'<{tag}>')
            stack.append((indent, tag))
        out.append(f'<li>{inline(text, code_tags)}')
    while stack:
        out.append(f'</li></{stack.pop()[1]}>')
    return ''.join(out)


def parse_table(lines):
    rows = []
    for line in lines:
        cells = line.strip().strip('|').split('|')
        if all(re.fullmatch(r'\s*:?-{3,}:?\s*', c) for c in cells):
            continue
        rows.append([plain(c) for c in cells])
    width = max((len(r) for r in rows), default=0)
    return [r + [''] * (width - len(r)) for r in rows]


def parse_blocks(body, code_tags=True):
    """Split a page body into a list of block dicts.

    Each dict has a ``type`` of ``richtext`` (``html``), ``callout`` (``kind``, ``html``),
    ``table`` (``rows``, first row is the header) or ``code`` (``lang``, ``text``).
    """
    blocks, rich = [], []
    lines = body.splitlines()
    i = 0

    def flush():
        if rich:
            blocks.append({'type': 'richtext', 'html': ''.join(rich)})
            rich.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith('```'):
            flush()
            lang = stripped[3:].strip()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith('```'):
                code.append(lines[i])
                i += 1
            blocks.append({'type': 'code', 'lang': CODE_LANGUAGES.get(lang, lang), 'text': '\n'.join(code)})
            i += 1
            continue
        m = CALLOUT.match(stripped)
        if m:
            flush()
            quote = []
            i += 1
            while i < len(lines) and lines[i].startswith('>'):
                quote.append(lines[i][1:].strip())
                i += 1
            parts, para = [], []
            for q in quote + ['']:
                if q:
                    para.append(q)
                elif para:
                    parts.append(f'<p>{inline(" ".join(para), code_tags)}</p>')
                    para = []
            blocks.append({'type': 'callout', 'kind': m.group(1).lower(), 'html': ''.join(parts)})
            continue
        if stripped.startswith('|'):
            flush()
            table = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                table.append(lines[i])
                i += 1
            blocks.append({'type': 'table', 'rows': parse_table(table)})
            continue
        h = HEADING.match(stripped)
        if h:
            level = len(h.group(1))
            rich.append(f'<h{level}>{inline(h.group(2), code_tags)}</h{level}>')
            i += 1
            continue
        if LIST_ITEM.match(line):
            group = []
            while i < len(lines) and lines[i].strip() and (
                    LIST_ITEM.match(lines[i]) or lines[i].startswith(' ')):
                group.append(lines[i])
                i += 1
            rich.append(render_list(group, code_tags))
            continue
        if stripped.startswith('[Screenshot:'):
            i += 1
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not (
                lines[i].strip().startswith(('```', '|', '#', '>')) or LIST_ITEM.match(lines[i])):
            para.append(lines[i].strip())
            i += 1
        rich.append(f'<p>{inline(" ".join(para), code_tags)}</p>')
    flush()
    return blocks


def parse_doc(path, root=None, code_tags=True):
    """Parse one source file into its setup header fields and body blocks."""
    path = Path(path)
    text = path.read_text(encoding='utf-8')
    header, _, body = text.partition('\n---\n')
    meta = {}
    for line in header.splitlines():
        m = re.match(r'^- \*\*(.+?):\*\*\s*(.*)$', line)
        if m:
            meta[m.group(1)] = m.group(2).strip()
    rel = path.relative_to(root) if root else Path(path.name)
    return {
        'id': str(rel.with_suffix('')).replace('/', '__'),
        'file': str(rel),
        'type': plain(meta.get('Page type', '')).split(' ')[0],
        'title': plain(meta.get('Title', path.stem)),
        'slug': plain(meta.get('Slug', '')),
        'menu': plain(meta.get('Docs menu name', '')),
        'urls': re.findall(r'`([a-z0-9_]+)`', meta.get('Attach to URL names', '')),
        'note': meta.get('Note', ''),
        'blocks': parse_blocks(body, code_tags),
    }


def discover(root, code_tags=True):
    """Return ``(home, full_docs, side_docs)`` parsed from a ``docs/wagtail`` folder.

    FullDocs keep their filename order (``01-…``, ``02-…``), which is the menu order.
    """
    root = Path(root)
    home_path = root / 'home-doc.md'
    home = parse_doc(home_path, root, code_tags) if home_path.exists() else None
    full = [parse_doc(p, root, code_tags) for p in sorted((root / 'full-docs').glob('*.md'))]
    side = [parse_doc(p, root, code_tags) for p in sorted((root / 'side-docs').rglob('*.md'))]
    return home, full, side
