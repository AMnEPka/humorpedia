# Архитектура Humorpedia

> Снимок состояния: `main` @ `1c65fca` (PR #27, 2026-04-21) + этап 0 (безопасность, ветка `claude/stage0-security`). ~340 файлов в git.
> Бэкенд ≈ 15k строк Python, фронтенд ≈ 30k строк JSX.

## 1. Общая схема

```
Браузер
  │  SPA (React 19, Vite)
  │  dev: :3000 → прокси /api /media /images /uploads → backend:8001
  │  cloud-шаблон: nginx (статика билда) :3000→80; API по REACT_APP_BACKEND_URL (вшит в билд)
  ▼
FastAPI (backend/server.py) :8001
  ├── /api/*          роутеры из backend/routes/
  ├── /uploads/*      StaticFiles  ← UPLOAD_DIR (/app/uploads), загрузки через админку
  ├── /media/*        StaticFiles  ← /app/media (volume imported_images_volume), запасной путь /app/frontend/public/media
  └── /images/*       StaticFiles  ← /app/images (docker volume images_volume, картинки сайта, напр. /images/kvn-team/x.jpg)
  │
  ▼
Единственный действующий стенд: локальный Compose с MongoDB 8.0.32 (база humorpedia). Cloud Compose — неиспользуемый шаблон с MongoDB 8.0.32. Один native PyMongo AsyncMongoClient из utils/database.py на worker/event loop; прежний pool50/min10, async close. Смена драйвера не мигрирует коллекции.
```

Middleware (от внешнего к внутреннему): CORS (`CORS_ORIGINS`; для точного списка origins разрешены credentials, при `*` — нет) → `SlowAPIMiddleware` (default 1000/мин на IP; `/auth/login` 20/мин, `/auth/register` 10/час, рейтинг 10/мин) → `CacheSyncMiddleware` (сверка поколения кэша перед GET, сброс кэша во всех воркерах после успешной записи; ratings — cache-neutral) → `CacheControlMiddleware` (обычные GET 200 → `public, max-age=60, stale-while-revalidate=300`; персонализированный рейтинг принудительно `private, no-store`).
Обработчики ошибок: `RequestValidationError` → 422 с `detail` без входных данных (тело не логируется); любое `Exception` → 500 (в `ENVIRONMENT=production` без деталей) с CORS-заголовком.

### Жизненный цикл бэкенда (lifespan)
1. `get_db()` → `app.state.db`
2. `create_indexes(db)` — все индексы (уникальные `slug`/`id`, text-индексы, `kvn.full_path`, `season_data.league_slug+year` и т.д.)
3. `ensure_admin_from_env(db)` (`services/admin_bootstrap.py`) — создаёт админа из `ADMIN_EMAIL`/`ADMIN_PASSWORD`, только если в БД нет ни одного admin
4. `ensure_competitions_synced`, `ensure_rosters_imported`, `ensure_show_appearances` — однократное построение производных данных, если соответствующие коллекции пусты
5. `views_counter.start(db)` — фоновая задача, раз в 30 с сбрасывает накопленные просмотры `$inc` в БД
6. на shutdown — flush счётчика, `close_db()`

## 2. Дерево репозитория

```
/
├── CLAUDE.md                     контекст для агентов (точка входа)
├── docs/ai/                      подробные справочники (этот файл и соседние)
├── README.md                     быстрый старт, прод, тесты
├── .env.example                  шаблон переменных окружения (копировать в .env)
├── .github/workflows/tests.yml   CI: pytest/API/browser smoke с отдельной MongoDB и seccomp-профилем после checkout
├── DOCKER_DEV.md                 запуск в Docker (dev)
├── DOCKER_VOLUME_SETUP.md        volume images_volume для /images
├── BACKUP_SYSTEM.md, RESTORE_BACKUP.md   бэкап/восстановление Mongo
├── PERFORMANCE_OPTIMIZATIONS.md  метод локальных замеров R11 и исторические оптимизации
├── docker-compose.yml            dev: mongodb(--auth) + backend(uvicorn reload) + frontend(yarn start, polling/HMR)
├── docker-compose-cloud.yml      неиспользуемый шаблон: mongodb(--auth, порт не публикуется) + backend(gunicorn 4×UvicornWorker) + backup(раз в сутки) + frontend(nginx); требует .env
├── uploads/2025/12, 2026/01      несколько загруженных картинок
│
├── backend/
│   ├── server.py                 приложение, индексы, первый админ из env, middleware, /api/stats, /api/random/{type}, /api/cache/stats|flush, /api/views/flush
│   ├── scripts/profile_api.py    R11: read-only GET замеры отдельной UUID-копии без lifespan; latency/CPU/RSS/explain
│   ├── start.sh                  entrypoint: restore_backup.py → exec CMD
│   ├── Dockerfile                python:3.11-slim-bookworm + signed Mongo8 repository (database tools/mongosh); ENTRYPOINT чинит CRLF
│   ├── Dockerfile-cloud          Bookworm без mongo tools, gunicorn26.2.0 (UvicornWorker)
│   ├── requirements.txt          прямые runtime-зависимости (pinned); requirements-dev.txt — pytest, включён только в локальный dev-образ
│   ├── init_admin.py             CLI: создать админа / сбросить пароль (--email, --username, --reset; пароль из ADMIN_PASSWORD или ввод)
│   ├── link_cities.py            cron-скрипт: обновить команды городов, не меняя редакционный список людей
│   ├── models/
│   │   ├── base.py               ContentType, TeamType, ContentStatus, SEOData, MediaFile, SocialLinks, BaseDocument, BaseContent
│   │   ├── competition.py        SeasonUpdate / Stage / Game / GameResult / ParticipantRef — валидация правки сезона
│   │   ├── content.py            Person, Team, Show, Article, News, Quiz, Wiki, KVN (+ *Create / *Update)
│   │   ├── modules.py            ModuleType (enum), схемы data модулей, PageModule, PageTemplate
│   │   ├── correction_suggestion.py  plain-text предложение правки и статусы редакционной очереди
│   │   ├── section.py            Section, SectionCreate/Update, SectionTree
│   │   ├── city.py               City (+Create/Update)
│   │   ├── user.py               User, UserRole, AuthProvider, OAuthData, TokenResponse…
│   │   └── media_browser.py      модели ответа /media/browse
│   ├── routes/
│   │   ├── auth.py               email login/register (лимиты), refresh (grace 30 дней), VK и Yandex OAuth; JWT-хелперы — в utils/auth.py
│   │   ├── users.py              управление пользователями (admin)
│   │   ├── content_people.py     люди + /people/search
│   │   ├── content_teams.py      команды (1682 строки): bulk-check/create, restore-logos, refresh (self-healing), переименование slug во всех сезонах
│   │   ├── content_kvn.py        КВН (1267 строк): иерархия, by-path, children, jury-stats, соседние сезоны, update с season_data
│   │   ├── content_shows.py      шоу с иерархией (by-path, children, hierarchy)
│   │   ├── content_articles.py / content_news.py / content_quizzes.py / content_wiki.py   простой CRUD через services/crud.py
│   │   ├── related_news.py       свежие связанные новости + глобальные admin-настройки
│   │   ├── content_search.py     поиск, автокомплит, по тегу, search-for-links, resolve-link, duplicate
│   │   ├── sections.py           иерархические разделы (full_path, дерево, каскадное удаление)
│   │   ├── cities.py             города; люди — редакционная подборка, команды — точное связывание по городу
│   │   ├── tags.py               теги, популярные, пересчёт usage_count
│   │   ├── comments.py           комментарии, лайки, модерация
│   │   ├── correction_suggestions.py  анонимная отправка предложений и очередь admin/editor
│   │   ├── ratings.py            анонимные оценки 1–10 для article/person/team/show
│   │   ├── media.py              загрузка файлов, браузер volume-папок, rename/delete в источнике
│   │   ├── templates.py          шаблоны модулей, default на тип, apply-to-teams (merge модулей)
│   │   ├── redirects.py          старые URL MODX → новые (old_urls + паттерны), auto-populate (через get_db)
│   │   ├── mongo_admin.py        сырой доступ к коллекциям: export/import/delete/aggregate/stats — только admin
│   │   ├── competitions.py       турниры, сезоны, перекрёстные ссылки команд (/api/competitions)
│   │   └── memberships.py        составы команд и карьера человека (/api/competitions/...)
│   ├── services/
│   │   ├── competitions.py       модель соревнований: season_data ⇄ сезон, participations, синхронизация (COMPETITIONS.md)
│   │   ├── memberships.py        составы: разбор текста «Состав команды», связь с людьми (PersonLookup), импорт
│   │   ├── modx_dump.py          потоковое чтение SQL-дампа MODX без MySQL (site_content, TV, теги) → ModxSite
│   │   ├── modx_content.py       импорт со старого сайта: HTML (сущности, пустые абзацы), ссылки старых URL → новые (LinkMapper), картинки, таблица фактов
│   │   ├── modx_people.py        страница «Человек» MODX → тело POST /content/people в формате админки + old_id/old_urls/рейтинг
│   │   ├── modx_cities.py        город MODX → POST /cities; редакционная подборка людей, очистка старых списков людей/команд
│   │   ├── modx_shows.py         раздел «Шоу» MODX → тело POST /content/shows; дерево раздела, адреса /shows/<путь> для LinkMapper; SPECIAL_PAGES — страницы с уникальной структурой
│   │   ├── modx_show_teams.py    страницы команд шоу MODX → тело POST /content/teams (show_id); составы, адреса команд для LinkMapper (link_builders)
│   │   ├── show_teams.py         команды шоу: team_url, show_id/full_path, slug в пределах шоу, kvn_team_query, attach_show_info
│   │   ├── season_projection.py   canonical CAS, durable claims, журнал и повтор проекций
│   │   ├── season_editor.py       transport legacy-редактора с canonical IDs
│   │   ├── competition_reconciliation.py  read-only сверка проекции сезонов, metadata и canonical round-trip; CLI report_competition_reconciliation.py
│   │   ├── editorial_decisions.py  атомарный claim редакционного решения, CAS/revision и освобождение только своего токена
│   │   ├── content_commands.py   создание person/team/show с явным db, scaffold и иерархия, связывание memberships/show_appearances; совместимые route wrappers
│   │   ├── crud.py               check_slug_unique, generate_unique_slug, sync/check primary_tag, update_tags_everywhere, build_query, create/update/delete/get_by_id_or_slug/list_content
│   │   ├── admin_bootstrap.py    создание первого админа из env, build_admin_doc()
│   │   ├── cache.py              CacheService на cachetools.TTLCache (kvn_pages, kvn_children, teams, team_lists, redirects, search, resolved_html, breadcrumbs) + синхронизация между воркерами (cache_meta)
│   │   ├── ratings.py            cookie-подпись, legacy baseline, upsert голоса и расчёт среднего
│   │   ├── views_counter.py      батч-счётчик просмотров
│   │   ├── link_resolver.py      ссылки при выдаче: актуальные адреса (slug, old_id, old_urls, паттерны), отсутствующие страницы — текстом; load_old_id_urls
│   │   ├── related_news.py       настройки, выборка ≤3 свежих новостей по явным связям
│   │   ├── related_news_migration.py  очистка старых HTML-вставок и перенос их связей
│   │   ├── tags.py               TagService.sync_tags / get_all / search
│   │   └── city_linking.py       точное сопоставление команд; список людей не строится по месту рождения
│   ├── utils/
│   │   ├── database.py           get_db()/close_db(): MONGO_URL или MONGO_HOST/PORT/USER/PASSWORD/AUTH_SOURCE, pool 10–50
│   │   ├── auth.py               JWT (create/verify/grace), get_current_user, require_user/staff/editor/moderator/admin, require_editor_on_write
│   │   ├── rate_limit.py         общий slowapi limiter
│   │   ├── slugify.py            транслитерация и slug
│   │   └── team_matcher.py       нормализация названий команд
│   ├── tests/                    pytest: test_auth_guards.py (все маршруты: запись без токена → 401/403; роли), test_competitions.py (конвертация, participations), test_memberships.py (разбор составов, роли), test_modx_import.py (дамп MODX, конвертация человека)
│   └── scripts/                  разовые скрипты данных (запуск: docker compose exec backend python scripts/<file>.py)
│       ├── migrate_related_news.py   старые секции «Новости» + humor_chronicles → структурированные связи (dry-run/--apply)
│       ├── seed_related_news_demo.py  10 маркированных локальных демо-новостей (--apply; --cleanup --apply)
│       ├── migrate_competitions.py    season_data → tournaments/seasons/participations (отчёт; --apply — запись)
│       ├── migrate_ratings.py        rating/votes_count → неизменяемые rating_baselines (dry-run; --apply — запись)
│       ├── import_people_modx.py      люди из SQL-дампа MODX через create_person (как админка): --ids/--slugs, --all (--batch 75), --list, --show, --apply, --update
│       ├── import_cities_modx.py      города из дампа: dry-run, --ids/--slugs/--all, --apply/--update; ручные связи сохраняются
│       ├── import_shows_modx.py       шоу из дампа MODX через create_show/update_show: --list, --ids, --tree, --publish, --show, --apply, --update
│       ├── import_show_teams_modx.py  команды шоу из дампа MODX через create_team/update_team: --list, --ids, --shows, --all, --publish, --show, --apply, --update
│       ├── fix_legacy_links.py        ссылки MODX в перенесённом контенте (teams/kvn/shows/people) → адреса нового сайта (--apply)
│       ├── restore_backup.py / restore_specific_backup.py   восстановление из backups/*.tar.gz
│       ├── migrate_urls.py            обновление старых URL в контенте, поиск битых ссылок
│       ├── auto_linker.py             автопроставление ссылок по текстовым совпадениям
│       ├── migrate_images_to_volume.py  перенос картинок в imported_images_volume
│       ├── fix_kvn_2011.py, fix_kvn_seasons_league_slug.py, fix_ml_kvn_before_2014.py, check_season_2011.py   починка season_data
│       ├── fix_duplicate_modules.py, remove_manual_games_tables.py, fix_team_types.py, restore_team_logos.py   починка команд
│       ├── export_season_team_results.py, analyze_1l_kvn_games.py   выгрузки/анализ
│       └── fix_mongo_user.py          пересоздание пользователя Mongo
│
├── frontend/                     см. FRONTEND.md
│   ├── vite.config.mjs           алиас @, четыре dev proxy, polling/HMR, legacy chunks и опциональная диагностика
│   ├── index.html                 вход Vite; public/config.js загружается до src/index.jsx
│   ├── jest.config.cjs            standalone Jest27; scripts/build.mjs — hooks lint gate + Vite build
│   ├── nginx.conf                SPA fallback, кэш статики 1y, no-store для index.html и config.js
│   ├── public/config.js          window.__BACKEND_URL__ = http://localhost:8001 для localhost
│   ├── plugins/health-check/     опциональный health-check для dev-сервера (`ENABLE_HEALTH_CHECK=true`)
│   └── src/ …
│
├── migration/                    СТАРЫЙ импорт из MODX (humorbd.sql). Новый импорт людей — backend/scripts/import_people_modx.py (см. DATA_MODEL.md «Импорт со старого сайта»)
│   ├── README.md, UNIVERSAL_IMPORTER.md
│   ├── import_people_from_sql.py основной импорт людей (--from-list --limit N --apply)
│   ├── universal_importer.py     импорт по описанию последовательности модулей
│   ├── parsers/                  парсеры HTML MODX: text, facts, timeline, gallery, members, photo, quiz, rating, social, tags, kvn_season
│   ├── kvn/                      списки страниц/команд КВН, process_seasons.py (HTML сезона → season_data), team_matcher.py, README_SEASONS.md (схема season_data)
│   ├── shows/                    импорт шоу и дочерних страниц
│   ├── *.json                    people_list, image_mapping, tag_mapping, tv_map, ratings…
│   └── прочее                    одноразовые extract_* / import_* скрипты и примеры
│
├── content/                      авторские тексты страниц КВН
│   ├── kvn-main.md, kvn-central-leagues.md, leagues/*.md   markdown с frontmatter (title, slug, full_path, meta_description, h1)
│   ├── kvn-pages-schema.json     JSON-schema страницы КВН
│   ├── OPEN_QUESTIONS.md         недостающие данные по лигам
│   └── update_kvn_pages.py       md → HTML → PUT /api/content/kvn (сохраняет системные модули, заменяет text_block); dry-run по умолчанию, --apply
│
└── backup/                       Dockerfile + backup.sh (mongodump → tar.gz, хранит KEEP_LAST_N) + restore.sh + run-loop.sh (BACKUP_INTERVAL)
                                  предусмотрен в неиспользуемом docker-compose-cloud.yml (раз в сутки, 14 архивов); в локальном Compose отсутствует
```

## 3. Переменные окружения

| Переменная | Где | Назначение |
|---|---|---|
| `MONGO_URL` | backend | полный URI; если нет — собирается из `MONGO_HOST/PORT/USER/PASSWORD/AUTH_SOURCE` |
| `DB_NAME` | backend | имя БД (по умолч. `humorpedia`) |
| `JWT_SECRET` | backend | секрет JWT (≥32 символов). В dev-compose — фиксированный небезопасный дефолт; в production без него сервер не стартует |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_USERNAME` | backend | первый администратор (создаётся, если админов нет; пароль ≥12) |
| `ENVIRONMENT` | backend | `production` — строгие проверки конфигурации, 500 без деталей |
| `VK_CLIENT_ID/SECRET/REDIRECT_URI`, `YANDEX_*` | backend | OAuth |
| `CORS_ORIGINS` | backend | через запятую или `*` |
| `UPLOAD_DIR` | backend | по умолч. `/app/uploads` |
| `BACKUP_DIR` | backend | `/app/backups` |
| `MONGO_INITDB_ROOT_USERNAME/PASSWORD` | compose | учётка Mongo (дефолт `humorpedia` / `change_me_in_prod`) |
| `REACT_APP_BACKEND_URL` | frontend | URL бэкенда (в prod вшивается build-arg) |
| `REACT_APP_USE_API_PROXY` | frontend | `true` → запросы на относительный `/api` |
| `DOCKER_ENV` | frontend | `true` → включает Docker polling для watch; HMR остаётся активным |
| `CACHEBUST` | frontend build | сброс кэша слоёв Docker |

## 4. Docker volumes

- `mongo_data` — данные Mongo
- `images_volume` → `/app/images` → URL `/images/*`
- `imported_images_volume` → `/app/media/imported/images` → URL `/media/imported/images/*` (server.py монтирует `/app/media`, запасной путь — `/app/frontend/public/media`). При старте четыре фирменных заглушки копируются из `backups/images/pattern/` в `pattern/` этого volume.
  Наполнение: папка `images/` старого сайта копируется в корень volume (`images/people/x.jpg` → URL `/media/imported/images/people/x.jpg`). Источники на машине владельца: `backups/images` (сентябрь 2026, 2359 файлов) и более полная `Downloads/images` (декабрь 2025, 3116 файлов; общие файлы совпадают побайтно) — залиты обе, 3128 файлов.
- `frontend_node_modules`, `frontend_media` (пустой, чтобы dev watcher не сканировал 3000+ картинок)
- prod: `uploads_data`, `backups_data`

## 5. Типовые потоки

**Открытие публичной страницы КВН** `/kvn/vl-kvn/vl-2009`:
`SectionDetailPage` (catch-all `/*`) → путь начинается с `kvn` (и не `kvn/teams`) → `GET /api/content/kvn/by-path/kvn/vl-kvn/vl-2009` (кэш 5 мин; ответ содержит `breadcrumbs` и `children`, в `season_data` дописываются `prev_season`/`next_season`); при ошибке — `GET /api/sections/path/...`. Прочие пути — сразу `sections/path`. Если у документа есть `season_data` — рендерится `SeasonDetailPage`, иначе модули + список детей. Если ничего не найдено — `GET /api/redirects/lookup?path=...` → `navigate(new_path)`.

**Редактирование сезона в админке**: `/admin/kvn/:id` → KVNEditPage + SeasonDataEditor →
GET/PUT `/api/competitions/seasons` с editor_data и отдельными версиями сезона/страницы.
Canonical CAS фиксирует журнал; season_projection обновляет legacy и participations.
При ошибке тело сезона уже сохранено, UI предлагает безопасный retry проекций.
Детали протокола — [COMPETITIONS.md](COMPETITIONS.md#запись-и-восстановление-r8-21102026).

**Авторизация админки**: `POST /api/auth/login` (только роли admin/editor/moderator пускаются в админку; `ProtectedRoute` проверяет `isStaff`) → `access_token` в `localStorage.admin_token`, пользователь в `admin_user` → axios-интерсептор добавляет `Bearer`; на 401 один раз пробует `POST /api/auth/refresh` (принимает токены, просроченные до 30 дней) → `useAuth` ещё и тихо обновляет токен каждые 6 ч. Токен удаляется только при подтверждённом 401/403, не при сетевых ошибках.

## 6. История проекта (важно для понимания кода)

- Изначально разработка шла через AI-платформу **Emergent**, частично через Cursor. Её служебные метаданные,
  тестовый протокол, live-API смоук-скрипты и неиспользуемый visual-edits-плагин удалены из актуального дерева 18.09.2026.
- Апрель 2026: рефакторинг Emergent — монолитный `routes/content.py` (~4300 строк) разбит на `content_*.py`, общий CRUD вынесен в `services/crud.py`, единое подключение к БД, refresh-токены, code splitting, text-индексы, rate limiting, in-memory кэш и батч-счётчик просмотров.
- Все локальные и удалённые ветки (`debugs`, `geography`, `jury_stats`, `kvn_leagues`, `new_media`, `emergent_*`, `conflict_160426_1510`) полностью влиты в `main`.
- Сентябрь 2026, этап 0 (Claude Code): авторизация через FastAPI-зависимости на всех операциях записи, `JWT_SECRET` из env, первый админ из env вместо `admin/admin`, Mongo с `--auth` в проде, синхронизация кэша между воркерами, устойчивое создание индексов, тесты + CI. Подробно — KNOWN_ISSUES.md, раздел «Исправлено».

## Optional public HTML (П3, локальный кандидат выпуска)

server.py после API/media вызывает register_public_html по строгим настройкам public_html_config; lifespan остаётся единственным. Default serving/indexing=false, canonical https://humorpedia.ru. Все публичные семейства, каталоги и служебные страницы читаются anonymous без views. Метаданные React получает через `/api/public-page-metadata`. Общий dispatcher разрешает canonical/legacy URL и возвращает настоящий 404 для неизвестной страницы; gateway больше не подменяет неизвестные URL SPA-оболочкой. Каталоги переиспользуют API read DTO в task-scoped DB-контексте, без замены глобального клиента. Sitemap — live published-only read с явно разрешёнными служебными страницами. Таблицы и значимый HTML сохраняются allowlist-проекцией; закрытые данные квизов и черновики выпусков не выводятся. Текущая приёмка — [выполнение П0–П3](tasks/production-release-execution-2026-11-06.md). Начальный HTML команды читает тот же `/competitions/teams/{id}/participations?games=true` DTO, что React; выводит канонические сезоны, итоги и все игровые строки. Обычные derived-модули «Список игр команды» исключаются точным React-предикатом. Утверждённые отдельные блоки «Архивные результаты» сохраняют исходные таблицы и не меняют статусы canonical seasons.

Структурированный сезон (`season_data` при `page_format != modules`) использует тот же публичный контракт, что React: непустые редакторские `facts` имеют приоритет над вычисляемой сводкой, вступление берётся только из `intro_html`, состав получает fallback города через общий read-only `kvn_team_data`. Архивные modules не участвуют в body/links/notices/OG такого сезона. `comment` и `additional_notes` этапа — буквальный текст; последнее показывается только при наличии дополнительных команд. Legacy pattern URL нормализуется в метаданных так же, как на frontend.

Dockerfile.public-html —optional backend-release/gateway-release targets с одним named artifact context public_html_release. Post-build manifest проверяет template/hashes; generated gateway-configs вне hashed build, config.js —runtime overlay. Действующие Dockerfiles/Compose/VPS не переключены. Corrupt release закрывает HTML503; gateway readiness проверяет пару release/mode. Fixture/ownership/control imports присутствуют только в scripts/seo wrapper. [R13e acceptance](tasks/r13e-html-integration-acceptance-2026-10-22.md).
