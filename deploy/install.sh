#!/bin/bash
# Запуск от alex на Debian 13 после подготовки роли и базы.
set -euo pipefail
umask 022
cd /srv/webproject/app
[[ $(id -un) == alex && -x ../.venv/bin/python && -f deploy/nginx.conf ]]
id webproject >/dev/null
sudo chgrp webproject /srv/webproject
sudo chmod 750 /srv/webproject
sudo install -d -o webproject -g webproject -m 700 /var/backups/webproject
sudo install -d -o webproject -g webproject -m 755 /var/www/webproject-static
if [[ ! -e ../.env ]]; then
    (umask 077; set -C
    ../.venv/bin/python - <<'PY' > ../.env
import secrets
from pathlib import Path
print(Path(".env.production.example").read_text().replace(
    "SECRET_KEY=", "SECRET_KEY=" + secrets.token_urlsafe(64)), end="")
PY
    )
fi
sudo chown root:webproject ../.env
sudo chmod 640 ../.env
../.venv/bin/python -m pip install -r requirements-production.txt
npm ci
npm run build
manage() {
    sudo -u webproject /srv/webproject/.venv/bin/python manage.py "$@" --settings=config.production
}
manage check --deploy
manage migrate --noinput
manage setup_school
manage collectstatic --noinput
for unit in webproject.service webproject-backup.service webproject-backup.timer; do
    sudo install -m 644 "deploy/$unit" "/etc/systemd/system/$unit"
done
sudo systemctl daemon-reload
sudo systemctl enable --now webproject.service webproject-backup.timer
sudo systemctl start webproject-backup.service
echo 'Проверьте вход и настройте Nginx по DEPLOY.md.'
