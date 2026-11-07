# Изолированная копия Humorpedia на VPS

Назначение: VPS `77.105.139.231`, Ubuntu 26.04, каталог
`/home/deploy/humorpedia-test`. Команды на VPS выполняет координатор.
Локальный Docker-стек не останавливать, не перезапускать и не изменять его БД.
Исходники, образы, экспорт и секреты готовятся отдельно; `.env` создаётся только
на VPS с владельцем `deploy`, режимом `0600`. Не выводить `.env`, `docker inspect`
с окружением или развёрнутый `docker compose config` в журналы/чат.

## Порядок

1. Подготовить защищённую копию выбранных исходников. Вне VPS собрать
   `backend/Dockerfile-cloud` и `frontend/Dockerfile-cloud` с тегами
   `humorpedia/backend:$RELEASE_ID`, `humorpedia/frontend:$RELEASE_ID`.
   Для frontend обязательно передать
   `--build-arg REACT_APP_BACKEND_URL=https://77.105.139.231`.
   В образах не должно быть `.env`, локальных дампов, SSH-ключей или медиатома.
2. Подтвердить отдельное SSH-подключение `deploy` по ключу. На VPS выполнить
   `sudo bash prepare-host.sh 77.105.139.231 RELEASE_ID`.
   Скрипт ставит зависимости, Certbot 5.8.0 и 1 ГБ swap, создаёт секреты;
   существующий `.env` сохраняет и завершает работу с сообщением.
3. Скопировать файлы этого каталога в каталог стека на VPS, загрузить образы
   через `docker load`. От имени root запустить `bash fetch-seccomp.sh`:
   официальный профиль Moby и LICENSE сохраняются вместе с хешами;
   из разрешающих правил убираются только `rseq` и `socketcall`.
   Остальные правила, включая исходный default `EPERM`, сохраняются.
   `seccomp=unconfined` не используется.
4. Из основного локального checkout выполнить:

   ```powershell
   node scripts/vps-test/export-local.mjs backups/vps-release-20261107/data-NEW
   ```

   Каталог должен отсутствовать. Команда читает MongoDB и медиа, пишет архивы
   только на хосте, проверяет количество и SHA-256 каждого документа/файла
   до и после. При несовпадении сохраняется `.incomplete`, экспорт не применять.
   Даже совпадение не гарантирует атомарный снимок standalone MongoDB между
   коллекциями: остановка, блокировка и oplog намеренно не используются.
5. Скопировать проверенный экспорт на VPS в защищённый каталог. Не включать его
   в webroot. Из каталога стека выполнить:

   ```bash
   sudo bash restore-target.sh --approved-new-target /absolute/export-directory
   ```

   Скрипт требует остановленные backend/frontend и пустую целевую app-БД.
   Восстанавливается только `humorpedia`, без source `admin` и без `--drop`.
   Медиатар проверяется до импорта; распаковка не создаёт вторую копию файлов.
   Затем одноразовый Python-процесс в backend image сравнивает все коллекции
   и медиа с `before.json`, без запуска ASGI/lifespan. Только после совпадения
   на целевой копии отключаются `site_settings._id=/^source_import_/` и очищаются
   `lease_token`/`lease_until`. При частичном сбое не повторять восстановление
   вслепую: пустая-БД проверка намеренно блокирует повторный импорт.
   Одноразовый проверяющий контейнер получает только дополнительный
   `DAC_READ_SEARCH`, чтобы читать смонтированный read-only приватный экспорт
   с владельцем `deploy`. Постоянный backend сохраняет `cap_drop: ALL`;
   права исходного каталога `0700` и файлов `0600` не меняются.

   Если MongoDB и медиа уже полностью восстановлены, но проверка остановилась
   до сравнения и до изменения расписаний, продолжить только со сверки:

   ```bash
   cd /home/deploy/humorpedia-test
   sudo bash restore-target.sh --verify-restored-target /absolute/export-directory
   ```

   Режим требует остановленные backend/frontend и уже работающую MongoDB,
   повторно проверяет экспорт, сравнивает все DB/media отпечатки, затем отключает
   расписания. Он не выполняет `mongorestore`, распаковку или старт приложения.
   Для дальнейшего smoke приватный manifest можно точечно скопировать в
   root-owned файл `0600` вне каталога экспорта; не ослаблять права incoming.
6. Включить HTTP только для ACME, получить доверенный IP-сертификат, затем HTTPS:

   ```bash
   sudo bash install-edge.sh bootstrap
   # Снаружи проверить HTTP/80: тело должно быть humorpedia-acme-probe-v1.
   curl --fail http://77.105.139.231/.well-known/acme-challenge/humorpedia-probe
   sudo bash install-edge.sh certificate
   sudo bash install-edge.sh https
   sudo docker compose --env-file .env -f compose.yml config --quiet
   sudo docker compose --env-file .env -f compose.yml up -d
   ```

   Bootstrap отвечает `503` на приложение. После HTTPS HTTP перенаправляет на
   фиксированный IP, сохраняя ACME webroot. Gate авторизации отсутствует.
   Host nginx ограничивает API до 10 запросов/с с burst 30, login/register/refresh
   до 5 запросов/мин с burst 5. Клиентский `X-Forwarded-For` перезаписывается
   адресом соединения. Frontend слушает только `127.0.0.1:8080`; MongoDB и backend
   портов на хост не публикуют. Backend работает с одним Gunicorn worker
   и пользователем `readWrite` только своей БД.
   HTTPS слушает только IPv4; `X-Robots-Tag` и `/robots.txt` запрещают индексацию
   тестовой копии. Перед отключением Ubuntu default nginx сохраняется root-копия.
7. Проверить доверенную HTTPS-цепочку и IP SAN снаружи, страницы, API, медиа,
   вход/выход, отсутствие открытых `8001`, `27017`, `8080` снаружи; на VPS —
   `docker compose ps`, `docker stats --no-stream`, OOM/restart counters,
   `ss -lntp`. Не выводить окружение контейнеров.
8. Проверить продление:

   ```bash
   sudo /opt/humorpedia-certbot/bin/certbot renew --cert-name humorpedia-test-ip --dry-run --run-deploy-hooks --no-random-sleep-on-renew
   systemctl list-timers humorpedia-certbot.timer
   ```

   Собственный systemd timer проверяет сертификат дважды в день; успешное
   продление выполняет `nginx -t` и reload через deploy hook. IP-сертификат
   использует обязательный профиль `shortlived`.
9. После нового независимого успешного SSH-подключения `deploy` выполнить
   `sudo bash harden-host.sh --confirmed-deploy-key-access`. Скрипт закрывает
   парольный/root SSH, оставляет UFW `22`, `80`, `443`. Сохранить текущую сессию
   и повторно проверить новый вход до её закрытия.

## Границы и эксплуатация

Фактическая приёмка и доступ: [эксплуатация](../../docs/deployment/vps-test-operations.md), [статус](../../docs/ai/tasks/vps-test-deployment.md). После обновления ОС проверены reboot/автозапуск/HTTPS. Временный NOPASSWD отключён с сохранением исходного правила в root backup; свежий SSH работает, sudo требует пароль deploy. Общий пункт проверки входа/выхода выше — сценарий, а не утверждение о полном UI-login/logout: API login проверен, браузером проверена форма входа.

- Предельные размеры памяти: MongoDB 384 МБ (WiredTiger 0.256 ГБ), backend
  320 МБ, frontend 64 МБ. Это исходная настройка для теста, не доказательство
  вместимости. Проверить OOM, swap и задержки на реальном VPS.
- Скопированные аккаунты сохраняют пароли и права. JWT-секрет новый, поэтому
  локальные токены не действуют на VPS; OAuth секреты не переносятся.
- Фоновые source import расписания отключены только на VPS. Обычные действия
  приложения после запуска (индексы, синхронизация доменных данных, счётчики)
  могут изменять целевую копию; точное сравнение выполняется до запуска.
- Автоматического backup-контейнера и гарантии резервирования здесь нет.
  Сохранить исходный проверенный экспорт вне VPS. Перед обновлением сделать
  отдельную резервную копию; не выполнять `down -v`, `--drop`, `prune` или
  удаление data для повтора без отдельного решения.
- Не собирайте образы на VPS с 1 ГБ памяти. После приёмки координатор может
  убрать переданные tar образов и транспортные копии архивов, предварительно
  проверив наличие резервной копии и точные пути; скрипты их не удаляют.

Первичные источники: [IP-сертификаты Certbot](https://letsencrypt.org/2026/03/11/shorter-certs-certbot/),
[параметры Certbot](https://eff-certbot.readthedocs.io/en/stable/man/certbot.html),
[официальные профили Moby](https://github.com/moby/profiles).
