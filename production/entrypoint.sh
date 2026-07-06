#!/bin/bash

export DJANGO_SETTINGS_MODULE=pipes.settings.production

echo "Starting PIPES web application..."

# Run database migrations
echo "Running database migrations..."
python manage.py migrate

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --noinput --clear

# Gunicorn server
echo "Starting Gunicorn server..."
gunicorn pipes.wsgi:application --bind 0.0.0.0:8000 --timeout 300 --workers 2
