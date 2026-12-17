#!/bin/bash
# Обновление приложения при неизменных параметрах Nginx и systemd.
set -euo pipefail
umask 022
cd /srv/webproject/app
[[ $(id -un) == alex && $(git branch --show-current) == main ]]
if [[ -n $(git status --porcelain) ]]; then
    echo 'Сначала сохраните локальные изменения.' >&2
    exit 1
fi
git fetch origin main
git merge-base --is-ancestor HEAD origin/main
if [[ $(git rev-parse HEAD) == $(git rev-parse origin/main) ]]; then
    echo 'Установлена последняя версия.'
    exit 0
fi
git rev-parse HEAD
sudo systemctl stop webproject.service
trap 'echo "Обновление прервано. Проверьте состояние базы и службы по DEPLOY.md." >&2' ERR
if ! sudo -u webproject /srv/webproject/.venv/bin/python manage.py backup_school \
    --before-update --settings=config.production; then
    echo 'Не удалось подготовить копию. Код не изменён, запускаю прежнюю версию.' >&2
    sudo systemctl start webproject.service
    exit 1
fi
git merge --ff-only origin/main
bash deploy/install.sh
sudo systemctl is-active webproject.service
