# R13r — явное модульное представление датированных страниц КВН

**Дата схемы:** 24.10.2026. **Обновлено:** 26.10.2026. **Статус:** вариант A реализован и проверен в worktree; commit/push не выполнялись.

Worktree `r5-zip-operations/humorpedia`, ветка `codex/local-page-builder`, HEAD `746bca8ea9aeb5aeb4ee0c98657fbb6880a36415`. R13q опубликован этим SHA; [GitHub40071732579](https://github.com/AMnEPka/humorpedia/actions/runs/40071732579) completed/success,5jobs/3browser-сценария. Машинная спецификация и hashes исследования — в [JSON](r13r-kvn-render-contract-design-2026-10-24.json).

## Почему следующий этап — контракт

После восстановления Лампы/девяти лиг/финалов осталось27ресурсов прежней очереди. Это годовые обзоры нескольких лиг, фестивальные и специальные страницы, жюри, отдельные сезоны. Год в URL не доказывает, что документ — один канонический сезон соревнования.

Инвентарь:73text+23table sections,8info,32ad_250+2ad_block_120,13tags widgets,5popular_articles,1hiddenpost_footer. В публичных полях content —241,371символ/28HTML-таблиц; info.table добавляет ещё6,124символа/8таблиц. Итого247,495символов/36таблиц. У12страниц29inline рекламных MODX-вызовов; у2537 нет родителя2536 на копии. Source alias часто отличается от overridden URI. Это отдельные решения о данных; импорт всех27 в R13r **не входит**.

Контекстная копия R13q:25,631records, SHA `89dbf5066ef9f8f73a9384a5d647a83be33a6a1426c5112b4238ea9cdd23d6ca`. Она read-only; новой copy и новых legacy-документов в этом исследовании нет.

## Воспроизведённая ошибка выбора представления

`get_kvn_by_path` вызывает `find_adjacent_seasons`, который извлекает год из slug/full_path и может найти соседей по общему родителю. Если сосед найден, API добавляет **только в ответ** season_data с prev_season/next_season, даже когда в сохранённом документе season_data отсутствует.

Две синтетические страницы, соответствующие форме будущих обзоров2021/2022, проверены настоящими функциями обработчика с существующим in-memory query adapter:

| Путь | Сохранённый season_data | Добавленный API объект |
|---|---|---|
|`kvn/league/2021`|нет|`{prev_season:"",next_season:"ligi-ms-kvn-2022-goda"}`|
|`kvn/league/ligi-ms-kvn-2022-goda`|нет|`{prev_season:"2021",next_season:""}`|

API сохранил sentinel modules в ответе, fixture-документы не изменились. Это actual backend function-path проверка без Mongo/HTTP-сервера/Uvicorn/app lifespan. Полная React-проверка пока не запускалась: её следствие установлено по коду — `SectionDetailPage` при truthy season_data возвращает `SeasonDetailPage`, который обычные modules не выводит. Кроме этого, TV-league-shaped URL может выбрать список сезонов вместо generic modules даже без season_data.

REST POST имеет ещё один путь: модель/route создают пустой season_data, а для дочерней страницы распознанной TV-лиги год в пути может автоматически добавить season metadata и запустить canonical bootstrap. Это не утверждение, что любая датированная страница при POST становится каноническим сезоном: условие зависит от родителя/league slug.

## Варианты

**A — рекомендуется:** opt-in признак модульной страницы. Только явно отмеченные обзоры выбирают generic modules, остальные сохраняют нынешнее поведение. Сначала реализовать и проверить контракт на синтетических fixtures; реальные27страниц классифицировать/переносить позже отдельными согласованными пакетами.

**B:** изменить общий автоматический критерий — отличать настоящий season payload от навигационного объекта для всех страниц. Нового поля нет, но изменится поведение неотмеченных legacy-страниц; сначала нужны их отдельная классификация и расширенная приёмка. Простого теста на наличие modules недостаточно: у настоящих сезонов modules могут быть архивными.

**C:** отложить эту ветку работ; отдельно проектировать канонический перенос подтверждённых сезонов с сохранением прозы в intro_html/extra_sections. Это не заменяет решение для годовых обзоров нескольких соревнований; классификация по одному году в URL запрещена.

## Конкретный контракт варианта A

Реализовано согласованное необязательное поле **`page_format: "modules"`** в KVN/model/create/update/public response. Отсутствующее/null значение в сохранённой странице означает прежний контракт. Не добавляются новые состояния «season»/«auto» и не переопределяется источник канонического сезона.

- **Чтение отмеченной страницы:** generic modules + существующие breadcrumbs/children/authored links. Не синтезировать season_data из календарных соседей и не переключать страницу в TV-league list/SeasonDetailPage. Автоматическая сезонная навигация не применяется к такому обзору; отдельный навигационный интерфейс не добавляется.
- **Запись отмеченной страницы:** сохранять marker через DTO, обычные create/update и admin save/reload. Не создавать пустой season_data из default модели, не запускать автоматический season bootstrap по году в URL. Omitted marker в partial update сохраняет существующий marker; явный null не должен незаметно снимать уже установленный modules — такой сброс конфликтует409 до отдельно согласованного преобразования формата.
- **Граница канонической модели:** marker несовместим с существующей canonical association или непустым структурированным season_data. Конфликт409 без мутации; неизвестное значение marker — validation422. Нельзя снять каноническую привязку/данные для обхода этой проверки. Защита обязательна для прямого PUT канонического сезона, общего canonical writer и путей projection retry/rebuild/replay: ни один из них не должен превращать modules-page в сезон или затирать marker.
- **Гонки/версии:** использовать существующие page/season versions, CAS/write claims и recovery journal. Не вводить независимую проверку до записи, оставляющую окно для одновременного canonical save. Тест должен доказать, что конкурирующие format/season writes не создают смешанное состояние. Cache invalidation сохраняется.
- **Админка:** существующее состояние подхватывает дополнительные поля при normalize, но save собирает whitelist — marker надо явно сохранить. Нового переключателя формата/автоматической классификации в интерфейсе не будет. Прежняя обязательная версия записи сезона сохраняется.
- **HTML:** использовать текущий generic ModuleRenderer; глобальное изменение санитайзера/HTML не входит. В R13r fixtures содержат только известный benign HTML. Будущие импорты требуют точной согласованной таблицы публичных полей и preflight по активным конструкциям; находки останавливают пакет, а не удаляются молча. Источник не исполняется.

Для уже существующей неконсистентной записи marker+canonical association/непустойseason_data чтение возвращает явный HTTP409, включая случай отсутствующей или устаревшей проекции season_data и оба пути cache-hit/cache-miss. Автоматического восстановления проекции на GET и выбора одного из двух представлений нет. Канонические данные сохраняются; R13r не создаёт и не исправляет такие реальные записи. Прямые записи и ручной retry/rebuild при конфликте также отклоняются409 без новой доменной мутации; ранее зафиксированный канонический результат прерванной операции не откатывается. Фоновый replay фиксирует конфликт штатным журналом и не перезаписывает modules-page. Проверка должна выполняться согласованно с существующими claims/CAS до доменной записи, а не отдельным предварительным запросом с окном гонки. Подробный порядок зафиксировать в плане после выбора схемы.

## Область будущей реализации и приёмка

| Область | Минимальное изменение/доказательство | Рекомендуемая модель |
|---|---|---|
| Models/API read | KVN/KVNCreate/KVNUpdate,by-path/by-id/cache: marker roundtrip,две dated module pages без response-only season_data | Sol/high |
| API/canonical writes | Create/update/common canonical writer: никаких bootstrap/default season_data для marker;409conflicts/versions/concurrency/journal сохранены | Astra/high |
| Public React | SectionDetailPage выбирает modules для marker,включая TVleague-shaped path; unmarked module/season/navigation controls unchanged | Sol/high |
| Admin | Load/save/reload marker preserved,legacy/canonical edit paths и версии не меняются | Sol/high |
| Изолированная интеграция | Synthetic marked pair+canonical/unmarked controls;API+React DOM/headings/tables/реальные переходы,owned UUID/nohostports/cleanup;проверка main baseline | Sol/high,независимый review Luna/high |

Нужно проверить negative inputs (unknown marker,conflicting canonical data,explicit null removal),stale versions и гонку format/canonical save,а также cache-hit/cache-miss до и после update. Обязательны отдельные сценарии прямого canonical PUT, POST /competitions/sync, projection retry/rebuild/replay и существующей canonical association при отсутствующей проекции страницы:409/записанный конфликт, без потери данных и без изменения принятой копии. Существующие backend/frontend/Mongo integration/browser-smoke проверки — по затронутым путям; новый регрессионный сценарий должен сначала воспроизвести дефект,затем пройти с opt-in contract.

Схема утверждена26.10.2026; конкретные шаги и результаты реализации приведены ниже.

## Границы и доказательства

Не меняются accepted R13q snapshot/основная БД/media,main checkout/стенд,импорт24СМИ,VPS,индексирование,Mongo topology. Не импортируются27ресурсов,не удаляются29рекламных строк,не конвертируются8info-таблиц/hiddenfooter,не создаётся родитель2536. Не исправляются «Омская сборная»/другие href. KVN server HTML/301 остаются отдельной задачей. Полный dev-sync/export-local не запускается.

`.cache/r13r/remaining-content-readiness.json` — инвентарь; `render-contract-review.json` — независимый static review; `dated-modules-probe.json` — actual backend function-path reproduction; `html-safety-readiness.json` — read-only scan публичных content/table полей27ресурсов. Скан не нашёл script/iframe/object/embed,event attrs,active URL по проверенным признакам и media attrs; это не полный браузерный/безопасностный аудит,не разрешение исполнения источника и не готовый импорт. Editor metadata `_this.value`/file_name_vis не рассматриваются как тело страницы. Hashes в task JSON; dump/полный HTML/сырые журналы в Git не добавляются.

Историческое основание запроса согласования по AGENTS.md: «До реализации спроси, если варианты меняют … пользовательское поведение … совместимость, архитектуру». Рекомендую A: только opt-in контракт и synthetic acceptance,без переноса реальных данных.

Независимый review уточнённой схемы: достаточно для архитектурного согласования, прежние замечания закрыты; `.cache/r13r/proposal-review-final.json`. Пользователь подтвердил вариант A26.10.2026; реализация завершена. Entry point POST /competitions/sync включён в будущую приёмку shared projection guard.

## План реализации — 26.10.2026

Пользователь подтвердил вариант A и реализацию в существующем worktree. HEAD до изменений746bca8; commit/push этой реализации отдельно не запрошены.

1. [x] Регрессионные тесты RED: DTO, create/read/update/cache/409, прямой canonical PUT и shared projection retry/rebuild/bootstrap; отдельные конкурирующие сохранения. Файлы backend/tests/test_kvn_page_format.py и test_kvn_page_format_integration.py. Модель Sol/high; проверка claims/CAS Astra/high.
2. [x] Минимальная backend-реализация: модели KVN, content_kvn, общий page-format guard и season_projection/competitions. Все canonical writes с ассоциацией kvn (включая write_page=False) согласуются с claim страницы; marker не снимается и не принимается через page_patch. Recovery сохраняет канонический результат и фиксирует ошибку, не затирая modules. Проверить RED→GREEN и текущие season/visibility suites. Модель Astra/high.
3. [x] React/admin: явный modules обходит сезонное/списочное представление, сохраняет children; админка сохраняет marker и не предлагает создать сезон для modules. Реальные component tests RED→GREEN; старые пути без marker неизменны. Модель Sol/high.
4. [x] Mongo integration и синтетический API/React пилот на owned UUID DB/сети без host ports, с отдельной frontend-сборкой; benign text/table, датированная пара, TV-shaped page, unmarked/canonical controls, save/reload и клики. Удалить только ресурсы своего run. Прогнать обязательные backend/frontend/lint/build/browser проверки по фактической конфигурации. Модель Sol/high.
5. [x] Независимый итоговый review, обновить API/DATA_MODEL/задачу/индекс и результаты. Повторно сверить accepted snapshot SHA, отсутствие27импортов/24СМИ/VPS действий и неизменность контейнеров основной среды. Модель Luna/high для review, Sol/high для интеграции.

Обнаруженное внешнее состояние:26.10 основная папка уже на codex/legacy-special-archives с чужими dirty changes, HEADca46155a. Не переключать её и не выполнять sync/restart: требование сохранить чужую работу важнее принудительного checkout main. Это внешнее расхождение фиксируется в результате; R13r выполняется только в согласованном worktree.

## Проверки реализации — 26.10.2026

- TDD:16новых backend contract tests первоначально failed; после реализации вместе с projection/visibility —381passed. Frontend targeted RED2fail→GREEN22pass; полный frontend371pass/59suites, lint+production build passed.
- Mongo/API:18passed с собственными UUID DB, в том числе direct canonical PUT, /sync, cache hit/miss, DTO422, explicit-null409, stale versions, marked/unmarked bootstrap и три управляемых interleaving; duplicate2RED→3GREENкейса. Копия противоречивого источника больше не вставляется до отказа.
- Полный backend с включёнными integration flags:1222passed/16skipped на состоянии до дополнительной duplicate-защиты; итоговая перепроверка после review фиксируется ниже. Node module-contract check и8tooling tests passed.
- Browser native run `d1740ac8a8b64389b7fb0c78ef4e213f`: весь существующий browser smoke + R13r passed. Четыре module cases на390/1120,3реальных перехода,2cache reads на marked page, admin save/reload,0pageerrors. Новая production release `b43b91095700704770fc91b8cb699b720f376dec8678eb0f6020cbed7a95a90d`.
- Native использует только собственные Mongo/backend/checker, общий namespace Mongo с network none, без host ports. Graceful shutdown/owned DB drop/exact-label container cleanup passed. Доступа к основной Mongo/media не было. Source accepted JSONL не подключался к изменяемой БД.

Implementation ruling: даже `write_page=False` обязан claim/CAS страницы и менять её updated_at при успехе; иначе generic marker update, прочитавший отсутствие association до bootstrap, мог завершиться после release. Журнал сохраняет write_page=false для восстановления без записи season_data. Старый intent без флага остаётся полным replay. Эта деталь необходима для согласованной защиты от гонки; тест stale-marker-CAS подтверждает её на Mongo.

## Итоговая приёмка — 26.10.2026

R13r готов локально в codex/local-page-builder, HEAD до изменений746bca8. Commit/push не запрошены и не выполнялись. Следующий шаг для оставшихся27ресурсов — отдельная классификация/точный согласованный пакет; разрешение на их перенос из R13r не следует.

- Итоговый backend: **1229passed,16skipped** на собственной Mongo с включёнными CI integration flags. Пропущены15 SOURCE_IMPORT_INTEGRATION тестов и1 отдельный HTML React opt-in; R13r Mongo/API выполнены. Совместный targeted API suite:20passed (12R13r+8прежних season tests). После ограничения чтения payload на cache hit дополнительно377read/visibility tests passed.
- Frontend:371passed/59suites;22targeted component tests; production build с lint прошёл. Tooling11tests прошли в Linux (в Windows отдельная попытка упёрлась в права symlink/отсутствующие host dependencies; продуктовый код под это не менялся). Module contract check и8Node tooling tests прошли.
- Финальный native run **946610553e354422be9ae5362b1e1e03**: полный browser smoke и новый R13r passed; та же release b43b91095700704770fc91b8cb699b720f376dec8678eb0f6020cbed7a95a90d,390/1120,триmarked+одинunmarkedcontrol,3clicks,adminsave/reload,0pageerrors. Graceful shutdown/owned DB removal/container cleanup passed.
- Независимый review нашёл1существенный пробел: missing-projection страница пропускалась bulk sync, конфликт не был durable. Исправлено и доказано RED→GREEN для present/missing projection: sync включаетmarkedpages, пишет идемпотентный audit в существующей season_projection_recoveries; повтор не создаёт дубликатов. Canonical outcome/page/participations не меняются. Дополнительный fault-injection выявил потерю projection_status=error при двойной сериализации; отдельный RED→GREEN unit и реальный API fault case подтверждают исправление. Повторный review не проводился; изменения проверены отдельными тестами и полным backend suite.
- Cache-hit не читает большой season_data канонических неотмеченных страниц; расширенное чтение/association guard нужны только modules. Отсутствие воспроизводимого perf ухудшения здесь не измерялось; p95 benchmark в R13r не заявляется.
- Accepted R13q JSONL SHA89dbf5066ef9f8f73a9384a5d647a83be33a6a1426c5112b4238ea9cdd23d6ca неизменен. Ни один из27ресурсов не переносился; импортер24СМИ, основная БД/media и VPS не изменялись.
- Основная папка до/после задачи остаётся на внешней ветке codex/legacy-special-archives/ca46155a с параллельными dirty changes; содержимое этих изменений не переключалось/не восстанавливалось. Их status fingerprint за время задачи изменился, поэтому неизменность чужих файлов не заявляется. Все3основных container ID/start/restart counters прежние, HTTP3000/8001=200. Вернуть эту папку наmain без вмешательства в параллельную работу сейчас нельзя; R13r не выполнял checkout/sync/restart.

Деталь реализации: в bulk sync добавлены только явноmarkedpages, а не все неотмеченные страницы без season_data — это закрывает согласованный missing-projection case и сохраняет прежнюю область обработки unmarked legacy. Format-conflict audit не переписывает доменный outcome; при ошибке записи audit операция сообщит ошибку, а не скроет её.

Evidence/команды/границы и hashes итоговых файлов — в task JSON и ignored .cache/r13r/acceptance.json. Полные журналы/синтетическая БД/сборка в Git не добавляются. Числа более ранних проверок выше сохранены как этапы; итоговые показатели — в этом разделе.
