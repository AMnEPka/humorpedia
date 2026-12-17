# API Humorpedia (`/api/*`)

Все роутеры подключаются в `backend/server.py` к `APIRouter(prefix="/api")`. Swagger: `http://localhost:8001/docs`.

Обозначения авторизации: 🔓 — открыто; 👤 — любой залогиненный (не забанен); ✏️ — admin/editor; 🗂 — admin/editor/moderator; 🛡 — только admin; 🧑‍⚖️ — admin/moderator.
Авторизация — заголовок `Authorization: Bearer <jwt>`.

> Проверки прав — FastAPI-зависимости из `backend/utils/auth.py`. Роутеры контента, `/sections`, `/cities`, `/tags`, `/redirects` подключены с `require_editor_on_write`: чтение открыто, любой POST/PUT/PATCH/DELETE — ✏️. Тест `backend/tests/test_auth_guards.py` обходит все маршруты и падает, если запись доступна без токена.

Соглашения:
- Для чтения контента `draft` и `published` доступны публично. `archived` доступен только авторизованным `editor/admin`; иначе detail/by-path/resolve-link возвращают 404, списки и связи исключают архив. `raw=true` меняет обработку данных, но не права. Отфильтрованный detail не увеличивает просмотры; публичные кэши команд и КВН не используются для редакторских ответов.
- Списки возвращают `{items, total, skip, limit}` (через `services/crud.list_content`; поле `modules` в списках исключено), параметры `skip`, `limit` (≤100), `status`, `tag`, `search`, иногда `letter`. Алфавитные списки дополнительно возвращают `available_letters`; значение `letter=other` объединяет названия с латинской буквы, цифры или символа. Каталоги людей и команд также возвращают `filters` с вариантами `{value, label}`.
- `GET .../{id_or_slug}` ищет по `_id` или `slug`; `PUT/DELETE .../{id}` — по `_id` (для КВН — по `id`, затем `_id`).
- Ответы с `response_model=dict` — сырые документы Mongo (`_id` — строка UUID).

## show_episodes.py — `/show-episodes`

| Метод | Путь | Описание |
|---|---|---|
| GET | `/archives/{archive_key}` 🔓 | Только опубликованные выпуски; `archive_key=gromkiy-vopros/kontakty`, `search` по гостю/номеру/тексту вопроса, `skip`, `limit`≤100; ответ `{episodes,total,skip,limit,title,archive_key}` |
| GET | `/episodes/{id}` 🔓 | Вопросы и ответы опубликованного выпуска, источник и таймкоды; для draft —404 |
| GET | `/drafts` ✏️ | Закрытая очередь, включая warnings/evidence; фильтр `archive_key`, `skip`, `limit` |
| POST | `/drafts/import` ✏️ | `{archive_key,episodes[]}`; привязка к официальному VK owner и video ID, draft по умолчанию; одинаковый источник не перетирает редакторский текст, изменённый повтор —409 |
| PUT | `/drafts/{id}` ✏️ | Поля выпуска/вопросов и обязательная `revision`; изменённая ревизия или опубликованный выпуск —409 |
| POST | `/drafts/{id}/reconstructions/{question_id}/confirm` ✏️ | `{revision}` — отдельное подтверждение текущей реконструкции вопроса «Громкого вопроса», с fingerprint, редактором и временем; устаревшая ревизия —409 |
| POST | `/drafts/{id}/publish` ✏️ | `{revision}` — атомарная публикация всего выпуска; неподтверждённые реконструкции —422, повтор —409 |

Подготовка видео работает отдельно от web API: [контекст и команды](tasks/legacy-special-archives.md). Редакторский UI — `/admin/show-episodes`.

У вопроса `text` хранит исходную формулировку, отдельный `reconstruction={text,reason}` — предлагаемую реконструкцию. Если исходного текста нет, `text=null` допустим только с реконструкцией. Импорт не принимает подтверждения; закрытая выдача включает серверные `reconstruction_reviews`. Правка вопроса снимает его подтверждение. Публично реконструкция доступна после подтверждения и публикации выпуска, с `text_kind=reconstruction`, без внутренних свидетельств/данных редактора. Прежние пакеты сохраняют свои import hashes.

## server.py (служебные)
| Метод | Путь | Описание |
|---|---|---|
| GET | `/` | версия API (лимит 100/мин) |
| GET | `/health` | liveness: `200 {"status":"healthy"}`; не обращается к MongoDB/контентному кэшу |
| GET | `/ready` | readiness: 200 `ready` или 503 `not_ready`; MongoDB, обязательные индексы и private storage; `Cache-Control: no-store` |
| GET | `/stats` | счётчики опубликованного контента, пользователей и тегов |
| GET | `/random/{content_type}` | случайный документ из каталога. `exclude_slug` исключает текущий slug, `published_only=true` оставляет опубликованные материалы, например для главной |
| GET | `/cache/stats` 🛡 | статистика кэшей и views_counter |
| POST | `/cache/flush` 🛡 | сбросить все in-memory кэши |
| POST | `/views/flush` 🛡 | принудительно записать просмотры в БД |

`/ready` открыт без авторизации. Ответ: `{"status":"ready","checks":{"mongodb":"ok","indexes":"ok","package_storage":"ok"}}`; при отказе соответствующее поле равно `error`. Mongo ping, чтение фактических уникальных индексов и файловая проба ограничены таймаутами по 1 с. Проверяются ключи/unique/sparse/partial filter/collation, а не имя индекса. Private-каталог должен существовать, находиться вне публичных media/uploads и допускать запись/чтение/удаление временного файла; readiness не создаёт отсутствующий каталог. Адреса БД, пути и ошибки драйвера в ответ не попадают. Оба probe-маршрута обходят контентный кэш; прежняя политика HTTP-кэширования `/health` сохранена.

## auth.py — `/auth`
| Метод | Путь | Описание |
|---|---|---|
| POST | `/login` | вход активных `admin/editor/moderator` по email и паролю, лимит 20/мин с IP |
| GET | `/me` 🗂 | данные текущей служебной сессии |
| POST | `/refresh` 🗂 | обновление служебного токена, допускается просрочка до 30 дней |
| POST | `/logout` 🗂 | ответ для совместимости с прежними служебными клиентами |

При каждом запросе с Bearer проверяется служебная роль токена и актуальный статус учётной записи. Регистрация, VK/Yandex OAuth и публичные профили сняты с маршрутизации.

## users.py — `/users`
| GET `` 🛡 (фильтры role/search/banned) · GET `/{user_id}` 🛡 · PUT `/{user_id}` 🛡 · POST `/{user_id}/ban` 🛡 · POST `/{user_id}/unban` 🛡 · DELETE `/{user_id}` 🛡 |
|---|

## Контент — `/content`

### Люди (`content_people.py`, коллекция `people`)
| Метод | Путь | Описание |
|---|---|---|
| POST | `/people` ✏️ | создать; если нет `primary_tag` — берётся из title с переставленными словами («Имя Фамилия» → «Фамилия Имя») |
| GET | `/people` | список; `status, tag, search, letter, city, role, team, show, sort=popular`; город — связь с городом или поле анкеты, роль — `bio.occupation`/`memberships.roles`, команда и шоу — структурированные связи; по умолчанию сортировка по title |
| GET | `/people/search?q=` | быстрый поиск для селекторов `[{id, name, slug}]` |
| GET | `/people/{id_or_slug}?raw=` | документ; ссылки проверяются, ссылки на людей с `foreign_agent=true` получают динамическую звёздочку и `foreign_agent_notice`; `raw=true` — как в данных (админка) |
| PUT | `/people/{id}` ✏️ | обновить (services/crud.update_content) |
| DELETE | `/people/{id}` ✏️ | удалить |

### Команды (`content_teams.py`, коллекция `teams`)
| Метод | Путь | Описание |
|---|---|---|
| POST | `/teams/bulk-check` ✏️ | проверить список названий на существование |
| POST | `/teams/bulk-create` ✏️ | массово создать команды (со scaffold модулей) |
| POST | `/teams/restore-logos` 🛡 | восстановить логотипы из старых полей |
| POST | `/teams` ✏️ | создать; `show_id` — команда шоу (адрес и `team_type` вычисляются, заготовки КВН не добавляются) |
| GET | `/teams` | список (кэш 2 мин); `status, team_type, tag, search, letter, show_id, city, league, year, show, sort=popular`; лига и год проверяются по одному участию в сезоне, `show` разрешается по ID/slug/названию; `team_type=kvn` — команды КВН (в т.ч. без `team_type`), `team_type={slug шоу}` — команды шоу; у элементов `url` и `show` |
| GET | `/teams/by-path/{шоу}/teams/{slug}` | команда шоу по адресу (публичная страница `/shows/…/teams/{slug}`): + `show`, `breadcrumbs`, ссылки проверяются |
| GET | `/teams/{id_or_slug}?raw=` | документ (кэш 5 мин), без записи при чтении; slug — только команды КВН (команду шоу — по `_id`); ссылки проверяются, `raw=true` — без обработки и кэша (админка); + `show`, `url` |
| POST | `/teams/{id_or_slug}/refresh` ✏️ | self-healing: scaffold фактов/модулей, авто-модуль «Список игр команды» из season_data, логотип, primary_tag |
| POST | `/teams-refresh-all` ✏️ | self-healing всех команд |
| PUT | `/teams/{id}` ✏️ | обновить; `show_id` (`""` — сделать командой КВН) и slug пересчитывают адрес; при смене slug команды КВН — обновляет ссылки во всех `kvn.season_data` и пересобирает сезоны (исторические названия не меняются) |
| DELETE | `/teams/{id}` ✏️ | удалить |

### КВН (`content_kvn.py`, коллекция `kvn`)
| Метод | Путь | Описание |
|---|---|---|
| GET | `/kvn/jury-stats?league_slug=vl-kvn&min_year&max_year` | агрегированная статистика жюри по season_data |
| POST | `/kvn` ✏️ | создать; вычисляет `level`, `full_path` от родителя (макс. уровень 4) |
| GET | `/kvn` | список |
| GET | `/kvn/by-path/{path}` | страница по `full_path` + `children` + `breadcrumbs` + prev/next сезон (кэш) |
| GET | `/kvn/{parent_slug}/children` | дочерние страницы |
| GET | `/kvn/{id_or_slug}?raw=` | документ; ссылки проверяются (как и в `by-path`), `raw=true` — как в данных (админка) |
| GET | `/kvn-hierarchy` | дерево |
| PUT | `/kvn/{id}` ✏️ | обновить (включая `season_data`, `jury_cards`); пересчёт full_path, очистка данных, инвалидация кэша |
| DELETE | `/kvn/{id}` ✏️ | удалить |

При передаче ненулевого `season_data` в PUT обязательны `expected_updated_at` страницы и `expected_season_updated_at` канонического сезона. Отсутствие/несовпадение любой версии — 409.
Отсутствующий/устаревший токен — `409`; явный `null` допустим для документа без версии или с `updated_at: null`.
Полный контракт — [версия записи сезона](COMPETITIONS.md#версия-записи-сезона-21102026).

### Явные модульные страницы КВН (R13r, 26.10.2026)

`KVN`/POST/PUT принимают необязательный `page_format: "modules"`; неизвестное значение —422.
Отсутствующий/null marker сохраняет прежний выбор представления. Для отмеченной страницы API не
синтезирует `season_data`/prev-next по году и не создаёт канонический сезон автоматически; пустой
`season_data` не сохраняется/не возвращается. React показывает обычные modules независимо от пути
телевизионной лиги, с breadcrumbs, children и авторскими ссылками. Админка сохраняет marker при save/reload;
переключателя формата и преобразования в сезон нет.

Omitted marker в PUT сохраняет значение; явный null для существующего modules —409.
Непустой `season_data` или canonical association несовместимы с modules: запись/дублирование и detail GET
(`by-path`, `by-id`, `raw`, cache hit/miss) возвращают409. GET не восстанавливает проекцию и не меняет данные.
Снять canonical association или marker через legacy/canonical editor для обхода проверки нельзя.
Защита общая для canonical PUT, bootstrap, projection retry/rebuild/replay и `/competitions/sync`.
Bulk sync сохраняет прежний ответ200 с per-page errors; явно отмеченные страницы проверяются также без `season_data`. Конфликт каноники записывается в существующий recovery journal.
Полный контракт/проверки — [R13r](tasks/r13r-kvn-render-contract-design-2026-10-24.md).

### Шоу (`content_shows.py`, коллекция `shows`)
POST `/shows` ✏️ (учитывает `parent_id`, считает `full_path`) · GET `/shows` (только корневые, `include_children=true` — все; `sort=popular` — по просмотрам) · GET `/shows/by-path/{path}` (+ `children`, `breadcrumbs`, ссылки проверяются) · GET `/shows/{_id|full_path}/children` · GET `/shows/{id_or_slug}?raw=` (ссылки проверяются, `raw=true` — для админки) · GET `/shows-hierarchy` · PUT `/shows/{id}` ✏️ · DELETE `/shows/{id}` ✏️

### Статьи / Новости / Квизы / Вики
Одинаковый CRUD через `services/crud.py`:
- Список статей: `sort=-created_at` (по умолчанию) или `-rating`; `exclude_archived=true` для публичных виджетов; `featured=true` для редакционной подборки.
- `articles`: POST `/articles` · GET `/articles` · GET `/articles/random` · GET `/articles/{id_or_slug}?raw=` · PUT `/articles/{id}` · DELETE `/articles/{id}`
- `news`: POST/GET `/news`, GET `/news/{id_or_slug}?raw=`, PUT/DELETE `/news/{id}`
  - В POST и PUT поле `sources` принимает массив объектов с названием `title` и абсолютной HTTP(S)-ссылкой `url`. В PUT пропуск поля сохраняет прежний список, `[]` очищает его. У старых записей поле может отсутствовать. Подписи источников в прежнем HTML автоматически не разбираются.
- `quizzes`: POST/GET `/quizzes`, GET `/quizzes/{id_or_slug}`, PUT/DELETE `/quizzes/{id}`
- `wiki`: POST/GET `/wiki`, GET `/wiki/{id_or_slug}`, PUT/DELETE `/wiki/{id}`

Все write — ✏️. Связи новости с целевыми страницами хранятся непосредственно в
`related_person_ids`, `related_team_ids`, `related_show_ids`.
Публичные GET статьи и новости проверяют внутренние ссылки и динамически добавляют пометку иностранного агента;
админка использует `raw=true`, чтобы не записывать сгенерированную разметку.

## related_news.py — `/related-news`

- `GET /{entity_type}/{entity_id}` 🔓, где `entity_type=person|team|show` — максимум три новости новее настроенного порога. Команда КВН и команда шоу различаются по `teams.show_id`; отключённый тип возвращает `enabled=false, items=[]`.
- `GET /settings` 🛡 и `PUT /settings` 🛡 — глобальные настройки: `enabled`, `freshness_days`, `max_items` (1–3), `apply_to.people/kvn_teams/show_teams/shows`.

## recommendations.py — `/recommendations`
`GET /?content_type={article|news|person|team|show|city|kvn}&content_id=&limit=` 🔓 — блок «Читайте также».
Первое место во включённом блоке может занимать одна закреплённая для всего сайта страница. Закрепление входит в общий лимит.
Затем при включённом типе `article` возвращаются статьи из `related_article_ids` в ручном порядке. Автоматическая часть
исключает URL, уже встречающиеся в данных страницы (для команд также в составах, проектах и турнирах), случайно выбирает
связанные страницы по прямым связям/общим тегам и резервирует одну карточку под находку из остального пула.
Псевдослучайный порядок стабилен в течение московских суток.
Типы результата: `article`, `person`, `kvn_team`, `show_team`, `show`, `city`, `kvn`, `quiz`, `news`; карточка содержит
`type`, `type_label`, нормализованный `cover_image` и готовый публичный `url`. Текущая страница, дубли, архивные и
отсутствующие документы исключаются; `draft` участвует наравне с `published`.

- `GET /settings` и `PUT /settings` доступны администратору. Поля `enabled`, `max_items`, `result_types` и `apply_to` управляют показом, лимитом, автоматическим подбором и типами исходных страниц. `pinned_item` задаёт одно общее закрепление, `excluded_items` — список индивидуальных исключений. Страница задаётся парой `type` и `id`. Старый клиент может сохранить настройки без этих двух полей. Для явного снятия закрепления передают `null`, для очистки списка — `[]`.
- `GET /pages?content_type=…&search=…` доступен администратору и возвращает карточки для выбора. Ответы административных запросов используют `Cache-Control: private, no-store`.

Запрет действует и на закрепление, и на ручные статьи, и на автоматический подбор. Сезоны КВН, сезоны шоу, сцены «Импровизация. Команды» и служебные подразделы шоу исключаются по данным самих страниц. Самостоятельное шоу внутри страницы студии остаётся доступным для подбора. На самой закреплённой странице первое место освобождается под остальные рекомендации.

### Поиск (`content_search.py`)
Во всех текстовых поисках `е` и `ё` эквивалентны: запрос `звезды` находит `Звёзды на НТВ` и ранжирует это совпадение как обычное совпадение по префиксу. Исходное написание данных не изменяется.

| Метод | Путь | Описание |
|---|---|---|
| GET | `/search-for-links?query=` | поиск для вставки внутренних ссылок в редакторе |
| GET | `/{content_type}/{id_or_slug}/resolve-link` | актуальный URL сущности |
| GET | `/search?q=` | поиск по названию и видимому тексту от 2 символов, включая страницы КВН. Группы сохраняют прежний формат, `search_rank` задаёт общую позицию с нуля. При совпадении в тексте `search_excerpt` содержит фрагмент для выдачи (60/мин) |
| GET | `/search/autocomplete?q=` | автокомплит от 2 символов, общая сортировка по релевантности (120/мин) |
| GET | `/search/by-tag?tag=` | материалы по точному тегу, включая города и КВН. Для тегов со знаками `/`, `#`, `?` передавать значение параметром. `skip` и `limit` применяются внутри каждой группы. Старый путь `/search/by-tag/{tag}` поддерживается |
| POST | `/{content_type}/{id}/duplicate` ✏️ | дублировать документ |

## sections.py — `/sections` (коллекция `sections`)
POST `/` ✏️ · GET `/` · GET `/tree` · GET `/{id_or_slug}` · GET `/{section_id}/children` · PUT `/{id}` ✏️ (пересчёт путей детей, защита от циклов) · DELETE `/{id}?cascade=` ✏️ · GET `/path/{path}`
Корневые маршруты доступны и со слэшем, и без (`/api/sections`, `/api/sections/`).

`GET /navigation/main` возвращает `items` с `name` и `href` для дополнительных опубликованных разделов, включённых в главное меню. Ответ использует `Cache-Control: no-store`.

## cities.py — `/cities` (коллекция `cities`)
POST `/` ✏️ · GET `/` · GET `/{id_or_slug}` · PUT `/{id}` ✏️ · DELETE `/{id}` ✏️ · GET `/{city_id}/related-people` · GET `/{city_id}/related-teams` · POST `/link-all` ✏️ · POST `/{city_id}/link` ✏️
(Корень — со слэшем и без.)

`GET /{id_or_slug}?raw=true` возвращает документ без обработки ссылок и динамических пометок для админки.
`POST /link-all` и `POST /{city_id}/link` пересчитывают команды по точному значению города, сохраняя
редакционный `related_person_ids` без изменений.

## tags.py — `/tags`
POST `` ✏️ · GET `` · GET `/popular` · GET `/{id_or_slug}` · PUT `/{id}` ✏️ · DELETE `/{id}` ✏️ · POST `/update-counts` ✏️

## homepage.py — `/homepage`

| Метод | Путь | Описание |
|---|---|---|
| GET | `` 🔓 | настройки главной и опубликованные материалы ручных подборок |
| GET | `/data` 🔓 | Снимок главной для React и первого HTML. Параметры `prefer` и `exclude` принимают список пар `тип:slug` через запятую. Для шоу используется `full_path`. Сервер проверяет публикацию и возвращает `Cache-Control: no-store`. |
| GET / PUT | `/settings` ✏️ | заголовок, быстрые ссылки, два блока материалов и карточки «Наугад» с ручным или автоматическим выбором |
| GET | `/options` ✏️ | поиск опубликованных материалов указанного типа для ручной подборки |
| GET | `/updates` ✏️ | До 60 предложений по фильтру `status=pending/approved/hidden/all`. Только редактору и администратору доступны фрагменты до и после правки. |
| GET | `/updates/options` ✏️ | Поиск опубликованной страницы по `kind=person/team/kvn/show` и `q` для ручного добавления |
| POST | `/updates/manual` ✏️ | Поля `kind`, `page_id`, `changed_at` и `reason` создают предложение без публикации |
| POST | `/updates/{id}/decision` ✏️ | `expected_revision`, `decision=approve/hide`, подпись `reason`. При устаревшей версии или изменении страницы до подтверждения сервер возвращает 409. |

Редактор доступен по `/admin/homepage`. Публичный React и исходный HTML используют одну конфигурацию. Устаревшая ручная ссылка на скрытый материал пропускается. Закрытая или скрытая карточка опроса исключается из выбора на главной.

## correction_suggestions.py — `/correction-suggestions`
| Метод | Путь | Описание |
|---|---|---|
| POST | `` 🔓 | принять обращение с формы «Контакты» или предложение исправления с явным согласием. Лимит 5/час на IP |
| GET | `` ✏️ | очередь «Обращения и правки». Фильтры `status` и `retention_due`, пагинация `skip/limit`, `Cache-Control: private, no-store` |
| PATCH | `/{suggestion_id}` ✏️ | перевести открытое обращение в `in_review`, `fixed` или `rejected`, сохранить комментарий редакции. При закрытии запланировать автоматическое удаление записи |
| PATCH | `/{suggestion_id}/retention-check` ✏️ | отметить проверку открытого обращения через 90 дней со дня поступления. После отметки обращение остаётся открытым |

Предложения правок передают путь и название страницы, раздел, текст и необязательные источник и email. Форма «Контакты» передаёт `/contacts` в `page_path`, тему в `section`, а также `sender_name`, `email` и `message`. Ответ `202` с `accepted: true` и `id` подтверждает запись в редакционной очереди. При заполненной ловушке `website` API возвращает `202` без `id` и пропускает запись.

Обе формы передают `consent_accepted: true` и действующий `consent_version` (`2026-11-17-local` на локальном кандидате). Сервер сохраняет версию и время `consent_accepted_at`. При закрытии в `fixed` или `rejected` дата `expires_at` запускает удаление в MongoDB в рамках 14 календарных дней. Открытые и ранее закрытые записи без поля `expires_at` автоматически не удаляются.

Обращения не меняют контент автоматически и не сбрасывают публичный кэш. Повторное решение уже обработанного обращения возвращает `409`.

## ratings.py — `/ratings`
| Метод | Путь | Описание |
|---|---|---|
| GET | `/{entity_type}/{entity_id}` 🔓 | байесовское среднее, публичный диапазон числа голосов и собственная оценка посетителя |
| PUT | `/{entity_type}/{entity_id}` 🔓 | поставить или заменить собственную оценку от 1 до 10; лимит 10/мин на IP |

`entity_type` — `article`, `person`, `team` или `show`. Анонимного посетителя определяет подписанная HttpOnly-cookie
`hp_rating_voter` сроком на год; браузер отправляет её только на `/api/ratings`. Повторный голос того же посетителя заменяет
его прежнюю оценку и не увеличивает количество голосов. Ответ всегда `private, no-store`, содержит
`{average, votes_label, my_score}`. Поле `average` содержит байесовское среднее с одним десятичным знаком или `null`, если голосов ещё нет. Публичные диапазоны числа реальных голосов: «менее 50 голосов»,
«50+ голосов», «100+ голосов», «250+ голосов», «500+ голосов», «1000+ голосов».
GET не создаёт `rating_baselines`: при отсутствии записи legacy-агрегат вычисляется в памяти; существующий baseline остаётся приоритетным. Инициализация baseline сохраняется перед записью голоса через PUT.

## polls.py — `/polls`
| Метод | Путь | Описание |
|---|---|---|
| GET | `` / `/` ✏️ | список определений для редактора |
| POST | `` / `/` ✏️ | создать определение опроса |
| GET | `/home` 🔓 | опубликованный открытый опрос для главной |
| GET | `/home/session` 🔓 | инициализирует общую браузерную сессию, переносит прежнюю cookie главной на `/api/polls`; 204 |
| GET | `/{poll_id}` 🔓 | открытый опрос показывает итоги после голоса. `voting_closed=true` показывает текущий итог без приёма или отмены голосов. `archive_mode=true` показывает исторический итог |
| GET | `/{poll_id}/edit` ✏️ | полное определение для редактора |
| PUT | `/{poll_id}` ✏️ | изменить; нельзя удалить вариант с историческими или новыми голосами |
| DELETE | `/{poll_id}` ✏️ | перевести в `archived` |
| POST | `/{poll_id}/vote`, `/home/{poll_id}/vote` | один голос на опрос, повтор → 409 |
| DELETE | `/{poll_id}/vote`, `/home/{poll_id}/vote` | отмена своего голоса, повторная отмена возвращает актуальное состояние |

Браузер передаёт `X-Humorpedia-Poll: home` для `/home` и `X-Humorpedia-Poll: standalone` для отдельного опроса. Оба входа используют одну подписанную cookie `hp_poll_voter` (`HttpOnly`, `SameSite=Strict`, `Secure` в production). Прежние клиенты отдельных опросов могут передавать Bearer-токен без маркера. Для записи и отмены по Bearer требуется право `vote`. Персональные ответы используют `Cache-Control: private, no-store`.

Голос хранится в `poll_votes` с детерминированным `_id={poll_id}:{user_id}`. Итоги открытого опроса складываются из агрегата новых голосов и `historical_votes`. Исторический архив отдаёт только `historical_votes`. До участия открытый опрос не раскрывает счётчики ни в API, ни в исходном HTML, включая данные со старым флагом `show_results_before_vote`.

## media.py — `/media` (коллекция `media` + файлы)
| Метод | Путь | Описание |
|---|---|---|
| POST | `/upload` 🗂 | загрузка в `UPLOAD_DIR/YYYY/MM` (≤10 МБ) |
| POST | `/upload-to-source` 🗂 | загрузка в папку volume (images / imported) |
| GET | `` 🗂 | список медиа из БД |
| GET | `/browse` 🗂 | браузер файлов volume (папки, поиск) |
| DELETE | `/source/delete` 🗂 | удалить файл из volume |
| PUT | `/source/rename` 🗂 | переименовать файл в volume |
| GET | `/{media_id}` 🔓 | метаданные |
| PUT | `/{media_id}` 🗂 | alt/caption |
| DELETE | `/{media_id}` 🛡 | soft delete |

## templates.py — `/templates` (коллекция `templates`)
POST `` ✏️(admin/editor) · GET `?content_type` · GET `/default/{content_type}` · GET `/{template_id}` · PUT `/{template_id}` ✏️ · POST `/{template_id}/set-default` 🛡 · DELETE `/{template_id}` 🛡 · POST `/{template_id}/apply-to-teams` 🛡 (мёрж модулей шаблона в существующие модули команд) · GET `/modules/types`

## redirects.py — `/redirects`
| GET `/lookup?path=` — ищет `old_urls` в kvn/teams/people/shows/articles/news + паттерны старых URL MODX; кэш 30 мин · PUT `/{collection}/{doc_id}/old-urls` ✏️ · POST `/auto-populate` ✏️ |
|---|
Кэш редиректов сбрасывается при изменении `old_urls`.

## mongo_admin.py — `/mongo` 🛡 (страница админки «База данных»)
GET `/collections` · POST `/export` (query/projection/sort/limit) · POST `/import` (insert/upsert/replace) · POST `/delete` (непустой query) · POST `/aggregate` · GET `/stats`

## competitions.py — `/competitions` (турниры, сезоны, перекрёстные ссылки)
GET `/tournaments?show=` · GET `/tournaments/{show}/{slug}` (турнир + сезоны) · GET `/seasons/{id}` · GET `/seasons/by-page/{page_id}` · PUT `/seasons/{id}` ✏️ (пишет и в `season_data` страницы) · GET `/unresolved` · POST `/sync` 🛡 · GET `/teams/{id_or_slug}/participations?games=`
PUT сезона всегда требует `expected_updated_at` из GET канонического сезона; конфликт или отсутствие токена — `409`. Админка передаёт `editor_data`, `page_update` и отдельный `expected_page_updated_at`. Ответ включает `editor_data`, `page_updated_at` и `projection_status`. После commit ошибка проекций возвращает 200/error; `POST /seasons/{id}/projections/retry` принимает только expected_updated_at и повторяет сохранённый журнал без смены версии. `POST /sync` восстанавливает проекции из каноники, не заменяет её legacy-данными. Протокол и CLI — [COMPETITIONS.md](COMPETITIONS.md#запись-и-восстановление-r8-21102026).
Подробно — [COMPETITIONS.md](COMPETITIONS.md).

## memberships.py — `/competitions` (составы, карьера человека)
GET `/teams/{id_or_slug}/members` · POST `/memberships` ✏️ · PUT `/memberships/{id}` ✏️ · DELETE `/memberships/{id}` ✏️ · POST `/memberships/import-rosters?team=` 🛡 · GET `/membership-links/review` ✏️ · PATCH `/membership-links/review/{id}` ✏️ · GET `/people/{id_or_slug}/career`

Очередь связей состава показывает кандидатов по совпадению имени, конфликты slug, отличающееся от страницы имя в составе
и отсутствующие цели исходных ссылок. `confirm` подтверждает предложенную
страницу, `link` выбирает другую, `reject` снимает только ссылку и сохраняет строку участника. Карьера человека использует
только сохранённые `person_id`, без обратного динамического связывания по имени.

## page_packages.py — `/page-packages` (закрытые методы ✏️)

GET `/capabilities`; POST `/preview` (ZIP до 50 MiB); GET `/{id}`; GET `/{id}/assets/{asset_id}`;
POST `/{id}/apply` — прежние `hash`, `reviewed`, `omit_relations`.
`preview/error → applying → applied`; обработанная ошибка: `applying → error` только своего владельца.
`applying` возвращает 409 без автоматического перехвата, даже при истёкшем старом lease.
Восстановление опубликованной страницы тоже требует свободного claim и не перезаписывает её.
После аварии процесс должен быть остановлен; освобождение выполняется отдельной операторской командой.
Успех снимает claim атомарно с applied, поздняя ошибка не меняет applied на error.
Изображения `/uploads/page-packages/...` публичны только после публикации.
Подробности — [конструктор и восстановление](PAGE_BUILDER.md#восстановление-зависшего-импорта-и-редакционного-claim).

## editorial_proposals.py — `/editorial-proposals` (все методы ✏️)

GET `` — очередь; POST `` — создание предложения; POST `/{id}/decide` — пакет accept/reject для изменений.

Карточка содержит целочисленный `revision` (0 для старых документов без поля).
В decide можно передать `expected_revision`: несовпадение возвращает 409 до записи контента.
Админка передаёт прочитанную версию; необязательность поля сохраняет старые клиенты.
Без версии конкурентные запросы сериализуются, но устаревшую карточку клиента обнаружить нельзя.

Перед побочными записями атомарно резервируется предложение; занятое предложение возвращает 409.
Прогресс сохраняется CAS по версии и исходному токену владельца. Внутренние `decision_claim` и `claim_recovery_audit` в HTTP-ответы не входят.
При обработанном завершении/ошибке снимается только собственный claim.
Если person уже обновлён, а прогресс предложения не сохранён, повтор с тем же значением подтверждается по единственной записи аудита;
попытка отклонить уже применённую правку, передать другое значение либо повторить без достоверного аудита возвращает 409.
После аварийной остановки процесса claim остаётся до управляемого освобождения оператором с увеличением revision.
Порядок и команда — [восстановление workflow](PAGE_BUILDER.md#восстановление-зависшего-импорта-и-редакционного-claim).
Это не контракт импорта источников `/editorial-imports`.

## editorial_imports.py — `/editorial-imports` (24СМИ, Вокруг ТВ, GoStandup, ЖАБА; все методы ✏️)

GET `` — очередь с `kind`, `status`, `source_id`, `skip`, `limit`; GET/PUT `/settings` — ежедневный сбор и последний отчёт;
POST `/import` — `urls` (до 10); POST `/scan` — `days` (1–30), `limit` (1–200), фоновый запуск с ответом 202;
PATCH `/{id}` — `revision`, редактируемый `payload`, `target_id`; POST `/{id}/approve` и `/{id}/reject` — `revision`.
`source_id`: `24smi` (по умолчанию), `vokrugtv`, `gostandup`, `zhaba`. GET `/settings` принимает его в query,
PUT `/settings` и POST `/scan` — в JSON. Настройки, lease, результаты и расписание отдельны для каждого источника;
старый `site_settings.source_import_24smi` продолжает использоваться без миграции. Источник URL определяется автоматически при `/import`, смешанный пакет разрешён.
`refresh_target: true` в PATCH явно принимает текущую версию целевой страницы после ручной сверки конфликта.
Повторное решение, конфликт версии или занятый сбор возвращают 409; одинаковое успешное решение идемпотентно.

`editorial_imports` хранит исходный URL/даты/хеш, очищенный текст, цель и её `base_updated_at`, статус, `revision` и аудит.
Коллекция закрыта от публичных API; `people`/`news` изменяются только при approve. Модель состояния:
`pending → publishing → accepted`, `pending/conflict → rejected`, конфликт цели → `conflict`.
Утверждение использует блокировку и маркер записи для восстановления без дубля после частичного сбоя.
`source_import_seen` хранит проверенные URL, source_id и хеш каталога людей/шоу; `site_settings.source_import_{source_id}` — расписание и lease между workers.
Для `zhaba` разрешён только публичный канал `https://t.me/s/zhabqua`: собираются все новые текстовые посты и подписи к медиа, без фильтра по каталогу. Посты используют `kind=news`, связи с людьми/шоу остаются редактируемыми. `/import` принимает `https://t.me/zhabqua/{id}` и варианты `/s/` / `telegram.me`, сохраняя одну каноническую ссылку. Медиа не загружаются.
Первый сбор ограничен `days`; последующие продолжаются от `last_post_id`, включая пропущенные за время простоя посты. Переходы идут только по ссылкам продолжения самой ленты. Лимит постов, 10 страниц или 10 минут оставляют `pending_page`, `pending_highwater`, `pending_since` для следующего запуска; позиция продвигается после завершения диапазона. Отчёт дополнен `pages`, `without_text`, `truncated`. Изменения уже обработанных постов автоматически не отслеживаются; обновлённый текст можно явно импортировать по URL.
Сбор только при работающем backend, по умолчанию выключен на новой БД. Подробности и проверки — [задача импорта](tasks/source-import-24smi.md).

## show_appearances.py — `/show-appearances` (участие людей в шоу)
GET `/people/{person_id}` 🔓 · GET `/teams/{id_or_slug}/projects` 🔓 · GET `/review` ✏️ · POST `/sync` ✏️ · PATCH `/review/{id}` ✏️ · POST `/review/{id}/create-person` ✏️.
Публичные методы отдают участие для страницы человека и сгруппированные индивидуальные проекты участников команды КВН. В выдаче человека `show_url` ведёт на проект, а `link_url` — на проект для индивидуальной записи и на команду для командной; командный агрегат отбрасывает записи с `team_id`. В существующие карточки участников шоу проверенные ссылки добавляет `content_shows.py`. Проверка, ручная привязка и создание одного черновика доступны редактору. Подробно — [SHOW_APPEARANCES.md](SHOW_APPEARANCES.md).


## Публичный HTML и метаданные — П3, 06.11.2026

При `PUBLIC_HTML_ENABLED=true` native gateway и `routes/public_html.py` обслуживают все публичные семейства: люди, статьи/новости, команды КВН/шоу, иерархические шоу/КВН/разделы, квизы, города, каталоги, главную, `/about`, `/contacts`, `/policy`, жюри, поиск и теги. Canonical документов берётся из существующих `link_resolver.URL_BUILDERS` / `show_teams.team_url`; старые `old_urls` и шаблоны перенаправляются только после проверки конечной доступной страницы. Неизвестная/архивная цель возвращает 404; ошибка БД или несовместимый release — 503. GET/HEAD имеют одинаковые статус/заголовки, HEAD без тела. API, admin, preview и assets обслуживаются своими маршрутами.

`GET /api/public-page-metadata?path=<pathname+query>` — анонимный read-only ответ `{status, metadata, canonical_path}`; применяется тот же release handshake. Данные редактора, Cookie/Authorization и raw-представление не используются. Каталоги/home/jury повторно используют действующие read DTO под task-scoped `scoped_read_database`: глобальный клиент не меняется, контекст сбрасывается при исключении/отмене и не передаётся новым задачам; HTTP rate-limit wrapper не расходует общую квоту искусственного клиента. Чтения HTML не увеличивают views и не запускают записи/проекции.

HTML тела проходят parsed allowlist: сохраняются значимые таблицы/rowspan/colspan, заголовки и inline anchors без active tags/атрибутов. КВН сохраняет contest scores, города, даты, жюри, примечания/Stage.comment, победителей и extra_sections; `page_format=modules` проверяется существующим guard без синтеза season_data. Квизы показывают вступление и число вопросов без ответов/объяснений. Выпуски — только `published` через `public_questions`, без evidence/warnings/reviewer. Архивные poll-модули используют `poll_for_public(..., user=None)`: вопрос, исторические counts/percent/total; UI и API не позволяют новое голосование.

Sitemap включает только опубликованные canonical документы и явно опубликованные служебные страницы, без документов со status=draft/archived, старых aliases и query URLs. Фильтры/поиск/теги — `noindex,follow`; пагинация имеет self-canonical с фактическим query. `SEARCH_INDEXING_ENABLED=false` сохраняет закрытый robots и пустой sitemap.

`/assets/gallery/{path}` — узкий legacy alias только существующих изображений из фактического media-root `imported/assets/gallery/`. Missing, traversal, symlink escape и не-изображения получают 404; namespace остальных Vite assets не проксируется. `/about`, `/contacts` и `/policy` используют `backend/data/public_static_pages.json` для заголовков, описаний и исходного HTML. При правке React-копии обновляйте снимок HTML и SHA-256 файла с LF. Этот реестр также определяет адреса страниц для резолвера ссылок и карты сайта.
