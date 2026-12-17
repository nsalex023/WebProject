# Развёртывание school.nslana.tech

Для Debian 13, PostgreSQL 18 на порту 5432, Python 3.13, Node.js 22, Nginx и systemd. DNS-запись в Cloudflare работает в режиме DNS only. Nginx использует существующие файлы сертификата и ключа. Для проксирования через Cloudflare отдельно настройте передачу реального IP от доверенных прокси.

Работайте по SSH как alex. Команды установки рассчитаны на новый проект с отдельной базой. Если имена пользователя, роли, базы или файлов уже заняты, выясните их назначение перед продолжением. Код должен быть в ветке main на GitHub. Не копируйте локальные .env, .venv, .postgres и node_modules.

## 1. Подготовка на сервере

Выполните один раз. В ранее созданной директории /srv/webproject уже есть виртуальное окружение. При первой установке на другом сервере создайте её с владельцем alex и правами 750, затем выполните в ней `python3 -m venv .venv`.

```bash
cd /srv/webproject
umask 022
git clone --branch main https://github.com/nsalex023/WebProject.git app
cd app
sudo adduser --system --group --no-create-home --home /nonexistent webproject
sudo chgrp webproject /srv/webproject
sudo -u postgres createuser --no-superuser --no-createdb --no-createrole webproject
sudo -u postgres createdb --owner=webproject webproject
sudo -u webproject psql -h /var/run/postgresql -d webproject -c 'SELECT current_user, current_database();'
```

Ожидаются два значения webproject. При ошибке подключения проверьте локальную аутентификацию peer. Открывать PostgreSQL в интернет не требуется.

## 2. Выбор данных до первого запуска

Для пустой базы сразу переходите к шагу 3. Для переноса с компьютера остановите локальный Django, оставьте PostgreSQL работающим и выполните в корне проекта на Linux следующие команды. Введите точное имя созданного файла при запросе.

```bash
.venv/bin/python manage.py backup_school
read -r -p 'Путь к архиву из backups/ — ' archive
scp "$archive" alex@svet.nslana.tech:/srv/webproject/transfer.dump
```

Архив содержит персональные данные, хеши паролей и фотографии. Переносите реальные данные только при наличии разрешения школы. На сервере выполните восстановление **только в новую пустую базу**. Если восстановление не удалось, остановитесь до миграций.

```bash
cd /srv/webproject/app
sudo -u webproject pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d webproject < ../transfer.dump
sudo -u webproject psql -d webproject -c 'SELECT count(*) FROM catalog_item;'
```

Сверьте число записей с исходной базой. После проверки переноса уберите архив из директории проекта в защищённое хранилище. Старые сеансы не будут действовать с новым ключом. До публикации отключите демонстрационные учётные записи и смените тестовые пароли.

## 3. Установка приложения

```bash
cd /srv/webproject/app
bash deploy/install.sh
```

Скрипт использует sudo для системных операций. Он создаёт /srv/webproject/.env при отсутствии файла, генерирует SECRET_KEY, устанавливает зависимости, собирает статику, применяет миграции и настраивает службы. Веб-процесс работает от webproject, код обновляет alex. Настройки смотрите в .env.production.example. При изменении .env перезапустите службу. Не запускайте local.sh на сервере.

В проверке Django ожидаются предупреждения security.W005 и security.W021. HSTS действует час только для этого имени. Поддомены и предварительное включение в список браузеров не задействованы. Остальные предупреждения разберите до публикации.

Если администратора ещё нет, создайте его на сервере.

```bash
sudo -u webproject ../.venv/bin/python manage.py createsuperuser --settings=config.production
```

Проверьте приложение до подключения Nginx. Ожидается HTTP 200.

```bash
sudo systemctl status webproject --no-pager
curl -I -H 'Host: school.nslana.tech' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8010/login/
```

## 4. Подключение HTTPS

Проверьте, что сертификат содержит цепочку промежуточных сертификатов и подходит домену. Закрытый ключ остаётся у Nginx. По имеющемуся сертификату продление нужно организовать до 28 мая 2027 года.

```bash
cd /srv/webproject/app
sudo openssl x509 -in /root/certs/certs.crt -noout -dates -checkhost school.nslana.tech
sudo install -m 644 deploy/nginx.conf /etc/nginx/sites-available/webproject
sudo ln -s /etc/nginx/sites-available/webproject /etc/nginx/sites-enabled/webproject
sudo nginx -t && sudo systemctl reload nginx
```

Не удаляйте default. Если Nginx сообщает о конфликте server_name, проверьте существующие конфигурации. Из интернета нужны порты 443 и 80 для перенаправления. Оставьте доступ к SSH. Порты 8010 и 5432 используются локально.

```bash
curl -I https://school.nslana.tech/login/
curl -I https://school.nslana.tech/static/dist/app.css
curl -I http://school.nslana.tech/login/
```

Ожидаются 200, 200 и 308. Проверьте вход, каталог, бронирование, выдачу, загрузку фотографии и возврат на вымышленных данных. Перепечатайте QR-этикетки с новым адресом. Чтобы отключить этот сайт, уберите только созданную ссылку sites-enabled/webproject и повторите проверку и перезагрузку Nginx.

## 5. Обслуживание

```bash
sudo journalctl -u webproject -n 50 --no-pager
sudo systemctl list-timers webproject-backup.timer
sudo journalctl -u webproject-backup.service -n 20 --no-pager
sudo ls -lh /var/backups/webproject
```

### Хранение резервных копий

В `/var/backups/webproject` действуют два независимых лимита. Для изменения добавьте параметры в `/srv/webproject/.env` через `sudoedit`. Значения по умолчанию работают и для существующих установок без этих строк.

| Параметр | По умолчанию | Когда создаётся копия |
| --- | --- | --- |
| `SCHOOL_BACKUP_KEEP` | 7 | В 03:00 по времени сервера, при установке, после обновления и при ручном запуске службы |
| `SCHOOL_BACKUP_UPDATE_KEEP` | 3 | Перед применением нового коммита через `deploy/update.sh` |

Минимум для каждой группы — 2. Срок зависит от частоты запусков. При одном обычном архиве в день хранятся последние семь дней. Обновления и ручные запуски сокращают этот период. При каждом запуске команда заново читает настройки.

Сначала создаётся временный файл. После успешной проверки чтения через pg_restore архив получает имя `school-YYYYMMDD-HHMMSS-ffffff.dump` или `school-before-update-YYYYMMDD-HHMMSS-ffffff.dump`. Только затем удаляются самые старые лишние архивы той же группы по времени в имени. При первой очистке учитываются и архивы предыдущей версии как обычные. **Заранее вынесите нужные исторические копии из этого каталога.** При снижении лимита за один запуск могут удалиться несколько файлов. Если создание или проверка завершится ошибкой, прежние копии сохранятся.

Для ручного запуска обычного копирования выполните `sudo systemctl start webproject-backup.service`. Для проверки размера используйте `sudo du -sh /var/backups/webproject`. Оставляйте место минимум для ещё одного полного архива. Лимит по количеству не ограничивает размер в байтах. Храните отдельную копию вне VPS и периодически проверяйте восстановление в пустую базу.

### Обновление

Для обновления в период без выдач выполните от alex после проверки изменений main следующее.

```bash
cd /srv/webproject/app
bash deploy/update.sh
```

При отсутствии новых коммитов скрипт завершает работу без остановки сайта. Если обновление есть, он выводит предыдущий коммит, останавливает приложение и создаёт отдельную копию. При ошибке копирования или ротации скрипт пытается запустить прежнюю версию и прекращает обновление до изменения кода. При успехе он применяет изменения и повторяет установку. Прямой git pull пропускает этот механизм. При первом переходе со старого скрипта предварительная копия ещё попадёт в обычную группу. При ошибке проверьте журнал, состояние службы и миграций. Для возврата к предыдущей версии используйте сохранённый коммит и совместимую копию в отдельной базе, переключив SCHOOL_DB_NAME в серверном .env. Не восстанавливайте архив поверх действующей базы. Изменения файла Nginx устанавливайте отдельно по шагу 4 без повторного создания ссылки.
