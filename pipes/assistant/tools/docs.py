"""Documentation tools: find the PIPES help pages that answer a question, and read one.

Only live pages with no Wagtail view restriction are read (`public()`), so a page limited to
a group or a login never reaches the assistant. Page bodies are flattened by
`helpers/doc_text.py`; the model answers from that text.
"""
from html import unescape

from pipes.assistant.helpers.doc_text import page_text, rank, terms
from pipes.assistant.helpers.format import cap, link
from pipes.docs.models import FullDoc, HomeDoc, SideDoc

SEARCH_LIMIT = 5


def _pages():
    """Readable documentation pages (those with a body), as specific page objects."""
    return [
        page
        for model in (FullDoc, HomeDoc, SideDoc)
        for page in model.objects.live().public()
        if page.url
    ]


def search_docs(user, query):
    """Rank the documentation pages for a question; return links with the best-matching excerpt."""
    words = terms(query)
    if not words:
        return "Please provide a search term."
    scored = []
    for page in _pages():
        score, snippet = rank(page, words)
        if score:
            scored.append((score, page.title, page, snippet))
    scored.sort(key=lambda row: (-row[0], row[1]))
    if not scored:
        return "No documentation pages found for that query."
    lines = []
    for _, _, page, snippet in scored[:SEARCH_LIMIT]:
        entry = f"- {link(page.url, page.title)}"
        if snippet:
            entry += f"\n  Excerpt: {snippet}"
        lines.append(entry)
    return cap("\n".join(lines))


def get_doc_page(user, title_or_slug):
    """Return the full text of one documentation page, found by title or slug."""
    # The model may pass back the escaped title of a link (`&amp;`) or the page's URL.
    text = unescape(str(title_or_slug or '')).strip()
    if not text:
        return "Please provide a page title."
    pages = _pages()
    slug = text.strip('/').rsplit('/', 1)[-1].lower()
    matches = [p for p in pages if p.title.lower() == text.lower() or p.slug == slug]
    if not matches:
        matches = [p for p in pages if text.lower() in p.title.lower()]
    if not matches:
        return f"Documentation page '{title_or_slug}' not found."
    if len(matches) > 1:
        lines = ['Several documentation pages match; ask for one of them:']
        lines.extend(f"- {link(p.url, p.title)}" for p in matches)
        return "\n".join(lines)
    page = matches[0]
    return cap(f"{link(page.url, page.title)}\n\n{page_text(page)}")
