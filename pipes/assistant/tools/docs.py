from wagtail.models import Page


def search_docs(user, query):
    """Search Wagtail FullDoc and SideDoc pages by keyword."""
    if not query:
        return "Please provide a search term."
    results = Page.objects.live().search(query)[:10]
    if not results:
        return "No documentation pages found for that query."
    lines = []
    for page in results:
        lines.append(f"- {page.title} — /docs/{page.slug}/")
    return "\n".join(lines)
