# Повторное развёртывание тестового VPS

Обновлено: 07.11.2026, Europe/Moscow. Статус: выполнено, публичный HTTPS работает.
Основание сборки: `codex/legacy-special-archives`, HEAD `ca46155a9640d4723c07b9fd1762a6e639563414` плюс согласованные незакоммиченные изменения. Ветка не переключалась. Продуктовые изменения принадлежат пользователю и не включаются в commit развёртывания.

## Результат и границы

Пользователь переустановил `77.105.139.231` и поручил развернуть **текущий локальный сайт, включая незакоммиченные изменения**, с локальными данными. Локальные контейнеры, БД и исходники приложения не менялись/не останавливались. Старые MODX-хостинг, DNS и почта не переключались. Адреса: https://77.105.139.231/ и /admin/login; дополнительного общего пароля нет. Аккаунты перенесены с прежними паролями/правами; JWT-secret и Mongo-пароли новые, локальная `.env` не копировалась. После переноса БД независимы.

Ubuntu26.04 обновлена, reboot на kernel7.0.0-43 выполнен; Docker29.1.3/Compose2.40.3 из Ubuntu repo, swap1ГБ. Один gunicorn worker; Mongo8.0.32 с app readWrite только humorpedia; Mongo/backend без host ports; Docker-web127.0.0.1:8080. Host nginx обслуживает80 (ACME/redirect) и IPv4 HTTPS443. UFW22limit/80/443, парольный/root SSH отключены. Временный NOPASSWD перемещён в `/root/humorpedia-provision-backups/sudoers-humorpedia-deploy-20261107.disabled`; свежий SSH работает, sudo требует пароль deploy.

## Проверенная версия и копии

- `backups/vps-release-20261107/source-2/`:433runtimeфайла, включая untracked модели/роутеры/сервисы, backend/data catalog и frontend. Исключены `.env`, private/backups/media/dependencies. SHA256 списка `9012ff48d2545d330ca1c9da0cb2c588b8c08645289c218627c98f3db420e2f1`; перед завершением все433 текущих файла повторно совпали со снимком.
- Backend/frontend image tag `20261107-9012ff48d254`, собраны отдельно вне VPS. API URL встроен `https://77.105.139.231`. Архив217684480байт, SHA256 `e05febb1d25156378953662fdff3aeaf516345c0ecd72f44fe979acaa0fdfd2d`.
- Экспорт `data-1`:33коллекции/35018документов/3160медиа, stable=true; canonical document/media fingerprints до/после совпали. Без container writes, остановок, lock и oplog. Standalone Mongo не гарантирует атомарный снимок между коллекциями, это записано в manifest.
- Dump9239484байт SHA256 `8303de72e117a0c557c7e4efcab76908ecabab057d5cbf6e854a3b3b798b05e2`; media1027015351байт SHA256 `8537c6f0a38672e8a51c1c9cecee25c14990dfd372c9c24107b69570b94ae893`. После передачи SHA256 совпали.
- Restore35018документов/0ошибок. **До backend start** все33коллекции и3160медиа совпали полностью. После сверки только на VPS отключены4source-importрасписания; локальная очередь не менялась.
- Исходные снимки/архивы сохранены в ignored backups с закрытой Windows ACL (владелец и SYSTEM). На VPS после проверки удалены только временные image/media transport-архивы, локальные копии сохранены. Runtime `/home/deploy/humorpedia-test`, небольшой dump/manifest в incoming700deploy. Приватные ключи TLS не скачивались по выбору пользователя.

## Приёмка

- Полный backend suite на отдельном snapshot без сети:600passed/23skipped/4существующихdeprecationwarnings. Integration opt-in и часть root tooling не запускались в backend-only snapshot.
- Полный frontend suite в отдельном builder:39suites/242tests passed. Production build успешен с существующими React hook warnings и устаревшим Browserslist. Live dependencies не менялись.
- После reboot все3VPSконтейнера поднялись автоматически healthy, restart0/OOMfalse. Реальный HTTPS /api/stats подтверждает Mongo/content; `/api/health` сам по себе лишь liveness.
- VPS-only smoke SHA256 `9b88222ce8005327d6c0c6a29a2a325fc9988db0c116997b880376c5493da4e6`: HTTPSкаталоги/архивы, anonymous read/writeguards, ошибочный пароль401 и успешный парольный вход уникального временного admin, JWT исходного admin, CORS exactorigin/credentials/denyotherorigin, byte-hash медиа из каждого непустого mount, wikiCRUD и upload/read/delete — PASS. Собственные временные wiki/media/user/file удалены, counts восстановились. Исходный admin last_login_at не менялся тестом.
- Финальный read-only audit:33коллекции/35018документов, counts совпали; полные хеши исходных users/editorial_imports/source_import_seen и остальных немутирующих коллекций совпали; все3160медиа exactpath/bytes/hash совпали, orphan upload нет.
- После публичных посещений изменились fingerprints people/kvn, также site_settings/cache_meta. До запуска данные были полностью равны; после запуска поля этих4коллекций не сравнивались. Логи GETdetail и счётчик просмотров объясняют вероятные изменения, но нельзя утверждать, что изменились **только** views.
- Browser по внешнему HTTPS: каталог людей с данными и форма админки загрузились без TLSwarning. Полный UI-login/logout/expired-session и авторизованный lazyэкран вручную не проверялись; положительный login проверен API.
- Внешний Windows curl без insecure: HTTPSstats200 и HTTP301 на фиксированныйHTTPSIP. Серия8пустыхloginPOST:6×422, затем2×429. Это проверка throttling, не перебор паролей.
- SSH effectiveconfig: pubkeyyes/passwordno/kbdinteractiveno/rootno/AllowUsersdeploy. Свежий SSH после удаления NOPASSWD: `SSH_OK_SUDO_REQUIRES_DEPLOY_PASSWORD`, HTTPSstats healthy. Привязки ports/ss/UFW проверены; независимый полный внешний portscan не выполнялся.
- Локальные Id/StartedAt/RestartCount буквально совпали: Mongo5b5e249e6919/2026-10-25T12:06:38.717942071Z; backend1d6a9ac7ddcb/2026-10-26T12:57:20.619024963Z; frontend3a423b772144/2026-10-26T12:57:20.816554306Z. Все running/restart0, localbackendhealthy и frontendHTTP200.

## HTTPS и эксплуатация

Доверенный Let's Encrypt IP SAN77.105.139.231, lineage `/etc/letsencrypt/live/humorpedia-test-ip/`, initial notAfter14.11.2026 10:53:48UTC. Certbot5.8.0 в отдельном venv, shortlived/webroot; timer enabled дважды в сутки+jitter. `renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew` успешен, nginx reload hook прошёл; service Resultsuccess/ExecMainStatus0. Никаких insecure/self-signed обходов. CA без email, отдельный мониторинг уведомлений не настроен.

Ресурсы финального снимка:1vCPU/956МБRAM/9,8ГБdisk, availableRAM594МБ, swapused271МБ, свободно1,4ГБ. Это тестовый стенд, не нагрузочная гарантия. CI/CD, почта/OAuth, регулярное внешнее резервирование и нагрузочные испытания не настраивались.

Команды доступа/обслуживания: [эксплуатация](../../deployment/vps-test-operations.md). Конфиги: [scripts/vps-test](../../../scripts/vps-test/README.md).

## Исправленные deployment-препятствия

Первый source snapshot пропустил nginx.conf — allowlist исправлен, пересобран source-2. ACME404 вызван intermediate0700 при umask077 — подтверждён nginx Permission denied/namei, все публичные ACMEdirs явно0755, внешний probe200/exactbody и issuance прошли. Root one-off reader с cap_dropALL не читал incoming700deploy — только ему добавлен DAC_READ_SEARCH; resume выполнил сверку без повторного restore/extract. Постоянный backend capabilities не расширены. Moby seccomp удаляет только rseq/socketcall из allow-list, defaultEPERM сохранён; Mongo работает без unconfined.

## Команда и доставка

Developer/reviewer/tester `gpt-6.1-sol/xhigh`; координатор интегрировал и выполнял Docker/SSH. Независимые статические проверки конфигов и cleanup завершены без блокеров. Runtime-результаты выполнены координатором; не выдавать их за самостоятельные SSH-прогоны помощников.

В локальный commit включаются только22новых файла развёртывания/приёмки/документации и собственные VPS-hunks CLAUDE. Чужие dirty/untracked приложения сохранены вне commit. Push/PR/merge не выполнялись. Следующее обновление — отдельное поручение с новой копией изменившейся VPS-БД/медиа; не заливать первоначальный localdump повторно.
