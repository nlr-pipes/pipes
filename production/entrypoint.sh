#!/bin/bash

export DJANGO_SETTINGS_MODULE=pipes.settings.production

echo "Starting PIPES web application..."

# Run database migrations
echo "Running database migrations..."
python manage.py migrate

# Run django commands
echo "Running Django commands..."
python manage.py sync_roles
python manage.py sync_families
# Create any missing user docs pages, SideDoc bindings and menu items from docs/wagtail/
# (existing pages are never overwritten, so edits made in Wagtail are kept)
python manage.py load_docs

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --noinput --clear

# Uvicorn server with chatbot
echo "Starting uvicorn server..."
uvicorn pipes.asgi:application --host 0.0.0.0 --port 8000
