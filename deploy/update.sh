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
git rev-parse HEAD
sudo systemctl stop webproject.service
trap 'echo "Обновление прервано. Проверьте состояние базы и службы по DEPLOY.md." >&2' ERR
sudo systemctl start webproject-backup.service
git merge --ff-only origin/main
bash deploy/install.sh
sudo systemctl is-active webproject.service
