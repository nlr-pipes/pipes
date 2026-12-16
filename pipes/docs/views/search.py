from django.shortcuts import render
from django.views import View

from pipes.docs.helpers.context import docs_page_context
from pipes.docs.helpers.search import search_pages, terms


class DocsSearchView(View):
    """Search the public documentation pages; open to anonymous visitors like the docs themselves."""

    template_name = 'docs-search-page.html'

    def get(self, request):
        query = request.GET.get('q', '').strip()[:200]
        results = []
        if terms(query):
            results = [{'page': page, 'snippet': snippet} for page, snippet in search_pages(query)]
        context = docs_page_context(request, {'query': query, 'results': results})
        return render(request, self.template_name, context)
