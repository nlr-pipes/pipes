from django.contrib import messages
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.configloader.validator import ConfigValidator


class ConfigFileCreateView(View):

    def get(self, request, *args, **kwargs):
        # Handle GET request
        context = {
            'right_sidebar_expanded': True,
        }
        return render(request, 'configfile-create.html', context)

    def post(self, request, *args, **kwargs):
        # Handle POST request
        data = request.POST.get('data', '')

        print("----Received configuration data:", data)

        if not data:
            messages.error(request, 'Configuration content is required.')
            context = {
                'right_sidebar_expanded': True,
            }
            return render(request, 'configfile-create.html', context)

        try:
            # TODO: Parse TOML content
            # import toml
            # parsed_config = toml.loads(config_content)

            # TODO: Validate the parsed configuration
            # validate_project_config(parsed_config)

            # TODO: Create project from configuration
            # project = Project.objects.create(
            #     name=parsed_config.get('project', {}).get('name'),
            #     config=config_content,
            #     created_by=request.user
            # )

            # TODO: Create related objects (phases, tasks, etc.)
            # create_project_structure(project, parsed_config)

            messages.success(request, 'Project created successfully!')
            url = f"{reverse('project_overview')}?k=P-dafdalw"
            return redirect(url)

        except Exception as e:
            # TODO: Handle specific exceptions (TOML parse errors, validation errors, etc.)
            messages.error(request, f'Error creating project: {str(e)}')
            return render(request, 'configfile-create.html', {
                'data': data,
                'right_sidebar_expanded': True,
            })
