#!/usr/bin/env bash
# Первый запуск и последующие старты локального сервера.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
    if command -v uv >/dev/null; then
        uv venv --python python3 .venv
    else
        python3 -m venv .venv
    fi
fi
python=.venv/bin/python
if ! "$python" -c 'import django, environ, psycopg, axes, openpyxl, defusedxml, qrcode, PIL; assert (5, 2, 8) <= django.VERSION[:3] < (5, 3, 0)' 2>/dev/null; then
    if command -v uv >/dev/null; then
        uv pip install --python "$python" -r requirements.txt
    else
        "$python" -m pip install -r requirements.txt
    fi
fi
if [[ ! -x node_modules/.bin/tailwindcss || ! -f node_modules/htmx.org/dist/htmx.min.js || package.json -nt node_modules || package-lock.json -nt node_modules ]]; then
    npm ci
fi
npm run build
if [[ ! -f .env && -z "${SECRET_KEY:-}" ]]; then
    (umask 077; set -C; "$python" -c 'import secrets; print("SECRET_KEY=" + secrets.token_urlsafe(64))' > .env)
fi
export DEBUG=1
"$python" -m config.local_postgres start
"$python" manage.py check
"$python" manage.py migrate
"$python" manage.py clearsessions
"$python" manage.py setup_school "$@"
if ! "$python" manage.py shell -c 'from accounts.models import User; raise SystemExit(0 if User.objects.filter(is_superuser=True, is_active=True).exists() else 1)'; then
    "$python" manage.py createsuperuser
fi
exec "$python" manage.py runserver 127.0.0.1:8000
