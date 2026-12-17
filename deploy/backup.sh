#!/bin/bash
set -euo pipefail
cd /srv/webproject/app
export DJANGO_SETTINGS_MODULE=config.production
../.venv/bin/python manage.py clearsessions
../.venv/bin/python manage.py backup_school
