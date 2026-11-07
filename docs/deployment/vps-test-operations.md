# Humorpedia на тестовом VPS

Адрес: https://77.105.139.231/ — публичный HTTPS без дополнительного общего пароля.
Админка: https://77.105.139.231/admin/login. Учётные записи и пароли приложения скопированы из локальной БД; это **не** SSH-пользователь deploy и не пароль root. Старый MODX-хостинг/DNS/почта не переключались.

Источник кода: текущая ветка `codex/legacy-special-archives`, HEAD `ca46155` плюс согласованные незакоммиченные изменения. Снимок433файлов SHA256 `9012ff48d2545d330ca1c9da0cb2c588b8c08645289c218627c98f3db420e2f1`; image tag `20261107-9012ff48d254`. После установки локальная БД и VPS-копия **не синхронизируются**. Дальнейшие локальные правки не появляются на VPS автоматически, CI/CD не настроен.

## SSH и sudo

На компьютере, PowerShell:

```powershell
ssh -p 22 -o IdentitiesOnly=yes -i "$env:USERPROFILE\.ssh\humorpedia_vps_new" deploy@77.105.139.231
```

Ключ без `.pub` — приватный, не отправлять другим людям. После завершения настройки временный NOPASSWD отключается; `sudo` требует пароль **deploy**, а не root. Если пароль забыт, задайте его через root-консоль хостера командой `passwd deploy`. Не включайте для этого root/password SSH наружу.

## Проверка состояния

В SSH-сессии на VPS:

```bash
cd /home/deploy/humorpedia-test
sudo docker compose ps
curl -fsS https://77.105.139.231/api/stats
sudo docker stats --no-stream
sudo docker compose logs --tail=60 backend
df -h /
free -m
sudo ss -lnt
sudo ufw status
```

`/api/health` проверяет процесс, но само по себе не доказывает доступность MongoDB. Смотрите также реальные списки/API статистики. Backend и Mongo не публикуются на хост; Docker-web только `127.0.0.1:8080`. Снаружи нужны22/80/443. Порт80 служит ACME и перенаправлению на HTTPS; не закрывать его.

Контейнеры имеют `restart: unless-stopped`; после ручного stop запускать `sudo docker compose up -d --wait`. Mongo и backend имеют отдельную внутреннюю сеть; backend один worker. Не использовать основной dev-Compose для управления VPS и не менять версию Mongo без отдельного backup/проверки.

## HTTPS

Certbot5.8.0 расположен в `/opt/humorpedia-certbot`. IP-сертификат Let's Encrypt использует профиль `shortlived` (около160часов). Продление проверяется systemd timer дважды в сутки со случайным сдвигом до часа, hook проверяет и reload nginx. Учётная запись CA без email: уведомлений по почте нет; отдельный мониторинг ошибок не настроен.

```bash
sudo systemctl list-timers humorpedia-certbot.timer --no-pager
sudo journalctl -u humorpedia-certbot.service -n 30 --no-pager
sudo /opt/humorpedia-certbot/bin/certbot certificates
sudo /opt/humorpedia-certbot/bin/certbot renew --cert-name humorpedia-test-ip --dry-run --run-deploy-hooks --no-random-sleep-on-renew
```

Не запускать два Certbot одновременно. Публичный ACME webroot `/var/www/humorpedia-acme` и его промежуточные каталоги имеют0755; это не каталог секретов. TLS private key и CA account находятся в `/etc/letsencrypt`, их не скачивали по выбору пользователя. Не открывайте эти файлы в чат/логи.

## Копии данных и обновление

Исходные source snapshot, дамп, media archive и архив образов сохранены на компьютере в ignored `backups/vps-release-20261107/`, закрытой Windows ACL. Экспорт data-1:33коллекции/35018документов/3160медиа; SHA256 до/после совпали. Копия полностью сравнена на VPS до первого backend start. Живой standalone Mongo без остановки записей/oplog не даёт гарантии атомарного snapshot между коллекциями; это честное ограничение выбранного read-only переноса.

На VPS временные transport-архивы images/media удалены **после** проверки и восстановления для освобождения диска; исходники архивов остались на компьютере. Текущий runtime и данные находятся в `/home/deploy/humorpedia-test`, исходный небольшой dump/manifest — `incoming/`. Это не регулярный автоматический backup после изменений VPS.

Не запускать `prepare-host.sh`, initial restore или export повторно вслепую. Первоначальные скрипты и границы — [scripts/vps-test/README.md](../../scripts/vps-test/README.md). После удаления большого transport-архива resume helper требует повторной передачи полного экспорта; не обходить проверки целостности.

Для будущего обновления нужны выбранный новый snapshot, новые образы, отдельная копия уже изменившейся VPS-БД/медиа и проверка места. Не заливать исходный local dump поверх изменённой VPS-БД без отдельного решения. Не использовать `docker system prune --volumes`, не собирать React/Python на этом малом VPS.

## Ограничения тестового стенда

- Ресурсы:1vCPU/956МБRAM/10ГБdisk и swap1ГБ. Нагрузочные испытания не выполнялись; запуск не доказывает готовность к5–10тыс.посетителей/сутки. Проверяйте диск перед загрузкой новых архивов, не храните большие дубликаты.
- На VPS выключены четыре расписания импорта источников; локальные настройки и очередь не менялись. Вручную включать сбор/публикацию на копии без необходимости не следует.
- Login/register/refresh ограничены5запросами/мин на IP с burst5; API10запросами/сек с burst30. HTTP429 означает срабатывание лимита. Это не защита от всех распределённых атак.
- Robots/noindex — просьба поисковикам, **не** контроль доступа. Стенд виден всем, кто узнает IP. Не передавать админский пароль всем тестировщикам.
- Почта, OAuth, CI/CD, регулярное внешнее резервирование и полный аудит безопасности не настраивались. Mongo использует ограниченный Moby seccomp fallback (запрещены rseq/socketcall), не unconfined.

Результаты фактической приёмки и оставшиеся ограничения: [статус развёртывания](../ai/tasks/vps-test-deployment.md).
