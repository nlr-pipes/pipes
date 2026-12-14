from wagtail.models import Page

from pipes.assistant.helpers.format import link

SEARCH_LIMIT = 10


def search_docs(user, query):
    """Search the published PIPES documentation pages by keyword.

    Only pages with no Wagtail view restriction are searched (`public()`), so a
    page limited to a group or a login never reaches the assistant."""
    if not query:
        return "Please provide a search term."
    results = Page.objects.live().public().search(query)[:SEARCH_LIMIT]
    lines = [f"- {link(page.url, page.title)}" for page in results if page.url]
    if not lines:
        return "No documentation pages found for that query."
    return "\n".join(lines)
