from django.shortcuts import render
from django.views import View


class DiagramCreateView(View):
    def get(self, request, *args, **kwargs):
        # Handle GET request
        return render(request, 'diagram-create.html')

    def post(self, request, *args, **kwargs):
        # Handle POST request
        pass
