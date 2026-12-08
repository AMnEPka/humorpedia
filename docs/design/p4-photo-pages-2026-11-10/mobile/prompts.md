# Мобильные страницы: промпты

Встроенный ImageGen, три независимых вызова. Порядок фактического показа: человек → команда → шоу. В каждом листе три ориентации и обе темы; это сравнение состояний одной схемы, не новые направления.

## person

Референсы:

- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photos-2026-11-10/source-atlas.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-2026-11-07/original-logo.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/04-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/toc/01-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photo-pages-2026-11-10/01-person.png`

```text
Create a polished realistic mobile-web UI design study for HUMORPEDIA, a Russian humor encyclopedia. Continue the EXISTING visual direction and the SAME ACTUAL ARTICLES AND PHOTO SOURCES from the references. This is MOBILE detail-page layout, not cards, not desktop squeezed down.
CURRENT DATE for grounding: 2026-11-10. Source facts are archived examples, preserve them; don't infer age/current status.
DELIVERABLE ONE LARGE SHEET for ONE page type, exactly SIX MOBILE PAGE FRAGMENTS arranged THREE COLUMNS x TWO ROWS. COLUMN1 PORTRAIT source, COLUMN2 LANDSCAPE source, COLUMN3 SQUARE source. TOP ROW LIGHT, BOTTOM ROW DARK. Each fragment represents a 390 CSS-pixel wide mobile website with a long ~1100–1200 pixel scroll capture, NOT a 390x844 viewport forced to fit everything. Sheet target size 1260x2500. No phone hardware or browser bezel. Outside panels only label columns «Вертикаль», «Горизонталь», «Квадрат» and rows «Светлая тема», «Тёмная тема». Large enough typography to read Russian facts. No option numbers.
REFERENCES: image1 actual source-photo atlas nine cells; image2 original logo; image3 approved typography/color; image4 approved TOC/icons; image5 prior desktop page composition and exact real examples. Desktop image is content/style grounding ONLY, don't copy two-column desktop layouts. Atlas cell number picks original subject/composition. Do not redraw or replace faces, change clothing, trim team members, crop poster lettering or distort source proportions. The same source must be identical in both themes.
COLOR/TEXT: pure white light background #FFFFFF, navy text; deep navy #0C2032 dark background, offwhite text; orange #FF8B00 accents. No cream. Medeo-like humanist sans, body17/25.5, h1~30/34, facts labels14/20 values15/22. Header and content full-width, 16px content side padding. No article cards, no ornamental boxes, no giant blank padding.
EXACT MOBILE TOP-TO-BOTTOM ORDER in all panels:
1. Compact 56px high header. ORIGINAL smile-tail HUMORPEDIA logo at left, about150–165px wide, then always-visible search icon, single-tap theme icon, hamburger at far RIGHT. Each control has44px touch area. Light-theme logo navy lettering + orange mark; dark-theme logo ORANGE lettering + ORANGE mark. No visible full navigation links. No theme dropdown, no system option.
2. Initial state full-width VERTICAL article TOC immediately below header, called «Оглавление», then4 links with outline icons and44px row targets. Light TOC white; dark TOC same navy as page. Subtle active tint and thin orange LEFT active edge. NO left sidebar, no horizontal sticky bar simultaneously, no scrollbars. This depicts the page before scrolling, so TOC is vertical. Include only entity-specific section labels. Family icon is two close people, not book.
3. Compact breadcrumbs, then2 orange-outline tags, naturally wrap ifneeded.
4. H1 article title left; small SHARE icon directly beside title in same heading row,44px target. Allow a long title to wrap; no standalone Share row and no duplicate short description under the title.
5. ONE PHOTO, CENTRED, fully visible at natural aspect ratio, on plain page surface; no frame, no blurred duplicate, no background fill panels, no drop shadow, no artificial white bars, no crop, no generated extension. Preserve original intrinsic proportions! Photo sizing CHANGES, not article order:
   PORTRAIT: photo height~280 CSSpx, width follows original ratio (~188–214px). Entire original full portrait or poster.
   LANDSCAPE: photo width358 CSSpx, height follows ratio (~205–239px), occupies text width. ALL team members visible.
   SQUARE: photo width224–240 CSSpx, height naturally corresponding (~230–240px), centered; not full-width giant square, not forced portrait. Near-square source stays near-square.
Do NOT align facts artificially across columns; each table begins~20px after ITS photo. Page height and facts position reflect different real proportions; no giant empty spacers.
6. FACTS table occupies the FULL358px content width BELOW photo, never to its side. Two columns with wrapping labels/values, calm alternating pale blue-gray stripes in light and slightly lighter navy stripes in dark, fine horizontal separators, no vertical grid. No cream or mustard rows. Don't truncate long names or hosts; row grows in height. No horizontal page overflow.
7. End each fragment just after the facts with a subtle cropped-page continuation. The scope ends HERE: later social/rating/article blocks remain below, not being redesigned or reordered. Don't add an article paragraph immediately after facts in person panels because social/rating placement is already planned there. No invented controls.
All6 panels must preserve same typography, same header height/controls, same content structure. Both themes alter colors only, never photo contents or geometry. White/nv body area must have enough space to show every supplied fact. Use variable natural content length, don't reduce text to fit.

ENTITY TYPE ЧЕЛОВЕК. Sheet heading «Человек · мобильная страница». TOC «Биография», «Личная жизнь», «Участие в шоу», «Хронология»; first active. Breadcrumbs «Главная / Люди / [surname]».
COLUMN1 PORTRAIT: source atlas cell1, original888x1190, Карим Курмангалиев, curly dark-haired young man blue T-shirt. Full portrait188? actual target width209,height280, no crop. Title «Курмангалиев Карим». Tags «Битва за время», «Карим Курмангалиев». Facts: «Полное имя» → «Карим Курмангалиев»; «Дата рождения» → «11 октября 2002 года»; «Место рождения» → «г. Уральск».
COLUMN2 LANDSCAPE: atlas cell2, original3888x2592, Дмитрий Пермяков, man with glasses/cream cardigan sitting atdesk, retain whole wide office shot. Photo358x239. Title «Пермяков Дмитрий». Tags «Москва», «ЛУНа». Facts: «Полное имя» → «Дмитрий Пермяков»; «Дата рождения» → «16 марта 1979 года»; «Место рождения» → «г. Москва».
COLUMN3 NEAR-SQUARE: atlas cell3, original449x431, Екатерина Моргунова, blonde woman in lilac top. Photo240x230, full original no face zoom. Title «Моргунова Екатерина». Tags «Однажды в России», «Пятигорск». Facts: «Полное имя» → «Екатерина Гурамовна Моргунова»; «Дата рождения» → «17 августа 1986 года»; «Место рождения» → «г. Пятигорск».
End below facts, don't add duplicate biography lead. Do not show social/rating areas in this scoped fragment. No empty social box.
```

## team

Референсы:

- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photos-2026-11-10/source-atlas.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-2026-11-07/original-logo.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/04-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/toc/01-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photo-pages-2026-11-10/02-team.png`

```text
Create a polished realistic mobile-web UI design study for HUMORPEDIA, a Russian humor encyclopedia. Continue the EXISTING visual direction and the SAME ACTUAL ARTICLES AND PHOTO SOURCES from the references. This is MOBILE detail-page layout, not cards, not desktop squeezed down.
CURRENT DATE for grounding: 2026-11-10. Source facts are archived examples, preserve them; don't infer age/current status.
DELIVERABLE ONE LARGE SHEET for ONE page type, exactly SIX MOBILE PAGE FRAGMENTS arranged THREE COLUMNS x TWO ROWS. COLUMN1 PORTRAIT source, COLUMN2 LANDSCAPE source, COLUMN3 SQUARE source. TOP ROW LIGHT, BOTTOM ROW DARK. Each fragment represents a 390 CSS-pixel wide mobile website with a long ~1100–1200 pixel scroll capture, NOT a 390x844 viewport forced to fit everything. Sheet target size 1260x2500. No phone hardware or browser bezel. Outside panels only label columns «Вертикаль», «Горизонталь», «Квадрат» and rows «Светлая тема», «Тёмная тема». Large enough typography to read Russian facts. No option numbers.
REFERENCES: image1 actual source-photo atlas nine cells; image2 original logo; image3 approved typography/color; image4 approved TOC/icons; image5 prior desktop page composition and exact real examples. Desktop image is content/style grounding ONLY, don't copy two-column desktop layouts. Atlas cell number picks original subject/composition. Do not redraw or replace faces, change clothing, trim team members, crop poster lettering or distort source proportions. The same source must be identical in both themes.
COLOR/TEXT: pure white light background #FFFFFF, navy text; deep navy #0C2032 dark background, offwhite text; orange #FF8B00 accents. No cream. Medeo-like humanist sans, body17/25.5, h1~30/34, facts labels14/20 values15/22. Header and content full-width, 16px content side padding. No article cards, no ornamental boxes, no giant blank padding.
EXACT MOBILE TOP-TO-BOTTOM ORDER in all panels:
1. Compact 56px high header. ORIGINAL smile-tail HUMORPEDIA logo at left, about150–165px wide, then always-visible search icon, single-tap theme icon, hamburger at far RIGHT. Each control has44px touch area. Light-theme logo navy lettering + orange mark; dark-theme logo ORANGE lettering + ORANGE mark. No visible full navigation links. No theme dropdown, no system option.
2. Initial state full-width VERTICAL article TOC immediately below header, called «Оглавление», then4 links with outline icons and44px row targets. Light TOC white; dark TOC same navy as page. Subtle active tint and thin orange LEFT active edge. NO left sidebar, no horizontal sticky bar simultaneously, no scrollbars. This depicts the page before scrolling, so TOC is vertical. Include only entity-specific section labels. Family icon is two close people, not book.
3. Compact breadcrumbs, then2 orange-outline tags, naturally wrap ifneeded.
4. H1 article title left; small SHARE icon directly beside title in same heading row,44px target. Allow a long title to wrap; no standalone Share row and no duplicate short description under the title.
5. ONE PHOTO, CENTRED, fully visible at natural aspect ratio, on plain page surface; no frame, no blurred duplicate, no background fill panels, no drop shadow, no artificial white bars, no crop, no generated extension. Preserve original intrinsic proportions! Photo sizing CHANGES, not article order:
   PORTRAIT: photo height~280 CSSpx, width follows original ratio (~188–214px). Entire original full portrait or poster.
   LANDSCAPE: photo width358 CSSpx, height follows ratio (~205–239px), occupies text width. ALL team members visible.
   SQUARE: photo width224–240 CSSpx, height naturally corresponding (~230–240px), centered; not full-width giant square, not forced portrait. Near-square source stays near-square.
Do NOT align facts artificially across columns; each table begins~20px after ITS photo. Page height and facts position reflect different real proportions; no giant empty spacers.
6. FACTS table occupies the FULL358px content width BELOW photo, never to its side. Two columns with wrapping labels/values, calm alternating pale blue-gray stripes in light and slightly lighter navy stripes in dark, fine horizontal separators, no vertical grid. No cream or mustard rows. Don't truncate long names or hosts; row grows in height. No horizontal page overflow.
7. End each fragment just after the facts with a subtle cropped-page continuation. The scope ends HERE: later social/rating/article blocks remain below, not being redesigned or reordered. Don't add an article paragraph immediately after facts in person panels because social/rating placement is already planned there. No invented controls.
All6 panels must preserve same typography, same header height/controls, same content structure. Both themes alter colors only, never photo contents or geometry. White/nv body area must have enough space to show every supplied fact. Use variable natural content length, don't reduce text to fit.

ENTITY TYPE КОМАНДА. Sheet heading «Команда · мобильная страница». TOC «История команды», «Состав», «Результаты», «Участие в шоу»; first active. Breadcrumbs «Главная / Команды / [title]».
COLUMN1 PORTRAIT: source atlas cell4, ORIGINAL GREEN473x619 poster «ДЕРЗКИЕ» with all FOUR people. Target214x280, original entireposter, notportraitofoneperson. Title «Дерзкие». Tags «Импровизация. Команды», «Санкт-Петербург». Facts: «Город» → «Санкт-Петербург»; «Сцена „Студенты Питер“» → «1/2 (2023в)». No fake filler facts.
COLUMN2 LANDSCAPE: source atlas cell5, ORIGINAL1280x853 wide photograph Камызяки, purplecostumesteam onKVNstage; keep allmembers acrossbothends. Target358x239. Title «Камызяки». Tags «Астрахань», «Камызяк». Facts: «Город» → «Астрахань, Камызяк»; «Год основания» → «2009»; «Капитан» → «Азамат Мусагалиев»; «Высшая лига» → «Чемпионы (2015)»; «Премьер-лига» → «Финал (2011)». Winner fact can have slim orange leftline, no huge orange/yellow background.
COLUMN3 SQUARE: source atlas cell6, ORIGINAL2000x2000 square PINK/BLACK poster «ИМПРОВИЗАЦИЯ КОМАНДЫ» with FOUR men. Target240x240. Preserve fulltext and entirebodies. Title «Нежные». Tags «Импровизация. Команды», «Москва». Facts: «Город» → «Москва»; «Четвёртый ТВ-сезон» → «1/8 финала». No invented facts tofillshorttable.
The short2rowtables do not need to occupytheheight of5rowtable. Don't vertically distribute/stretch content to fill equal cards. Six panels have identical width and typographic scale; same source image dimensions exactly in both themes. The sheet can show natural different bottom heights on a shared surface. All panels are long mobile pagefragments, not entirely withinoneviewport.

```

## show

Референсы:

- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photos-2026-11-10/source-atlas.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-2026-11-07/original-logo.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/04-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/toc/01-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-photo-pages-2026-11-10/03-show.png`

```text
Create a polished realistic mobile-web UI design study for HUMORPEDIA, a Russian humor encyclopedia. Continue the EXISTING visual direction and the SAME ACTUAL ARTICLES AND PHOTO SOURCES from the references. This is MOBILE detail-page layout, not cards, not desktop squeezed down.
CURRENT DATE for grounding: 2026-11-10. Source facts are archived examples, preserve them; don't infer age/current status.
DELIVERABLE ONE LARGE SHEET for ONE page type, exactly SIX MOBILE PAGE FRAGMENTS arranged THREE COLUMNS x TWO ROWS. COLUMN1 PORTRAIT source, COLUMN2 LANDSCAPE source, COLUMN3 SQUARE source. TOP ROW LIGHT, BOTTOM ROW DARK. Each fragment represents a 390 CSS-pixel wide mobile website with a long ~1100–1200 pixel scroll capture, NOT a 390x844 viewport forced to fit everything. Sheet target size 1260x2500. No phone hardware or browser bezel. Outside panels only label columns «Вертикаль», «Горизонталь», «Квадрат» and rows «Светлая тема», «Тёмная тема». Large enough typography to read Russian facts. No option numbers.
REFERENCES: image1 actual source-photo atlas nine cells; image2 original logo; image3 approved typography/color; image4 approved TOC/icons; image5 prior desktop page composition and exact real examples. Desktop image is content/style grounding ONLY, don't copy two-column desktop layouts. Atlas cell number picks original subject/composition. Do not redraw or replace faces, change clothing, trim team members, crop poster lettering or distort source proportions. The same source must be identical in both themes.
COLOR/TEXT: pure white light background #FFFFFF, navy text; deep navy #0C2032 dark background, offwhite text; orange #FF8B00 accents. No cream. Medeo-like humanist sans, body17/25.5, h1~30/34, facts labels14/20 values15/22. Header and content full-width, 16px content side padding. No article cards, no ornamental boxes, no giant blank padding.
EXACT MOBILE TOP-TO-BOTTOM ORDER in all panels:
1. Compact 56px high header. ORIGINAL smile-tail HUMORPEDIA logo at left, about150–165px wide, then always-visible search icon, single-tap theme icon, hamburger at far RIGHT. Each control has44px touch area. Light-theme logo navy lettering + orange mark; dark-theme logo ORANGE lettering + ORANGE mark. No visible full navigation links. No theme dropdown, no system option.
2. Initial state full-width VERTICAL article TOC immediately below header, called «Оглавление», then4 links with outline icons and44px row targets. Light TOC white; dark TOC same navy as page. Subtle active tint and thin orange LEFT active edge. NO left sidebar, no horizontal sticky bar simultaneously, no scrollbars. This depicts the page before scrolling, so TOC is vertical. Include only entity-specific section labels. Family icon is two close people, not book.
3. Compact breadcrumbs, then2 orange-outline tags, naturally wrap ifneeded.
4. H1 article title left; small SHARE icon directly beside title in same heading row,44px target. Allow a long title to wrap; no standalone Share row and no duplicate short description under the title.
5. ONE PHOTO, CENTRED, fully visible at natural aspect ratio, on plain page surface; no frame, no blurred duplicate, no background fill panels, no drop shadow, no artificial white bars, no crop, no generated extension. Preserve original intrinsic proportions! Photo sizing CHANGES, not article order:
   PORTRAIT: photo height~280 CSSpx, width follows original ratio (~188–214px). Entire original full portrait or poster.
   LANDSCAPE: photo width358 CSSpx, height follows ratio (~205–239px), occupies text width. ALL team members visible.
   SQUARE: photo width224–240 CSSpx, height naturally corresponding (~230–240px), centered; not full-width giant square, not forced portrait. Near-square source stays near-square.
Do NOT align facts artificially across columns; each table begins~20px after ITS photo. Page height and facts position reflect different real proportions; no giant empty spacers.
6. FACTS table occupies the FULL358px content width BELOW photo, never to its side. Two columns with wrapping labels/values, calm alternating pale blue-gray stripes in light and slightly lighter navy stripes in dark, fine horizontal separators, no vertical grid. No cream or mustard rows. Don't truncate long names or hosts; row grows in height. No horizontal page overflow.
7. End each fragment just after the facts with a subtle cropped-page continuation. The scope ends HERE: later social/rating/article blocks remain below, not being redesigned or reordered. Don't add an article paragraph immediately after facts in person panels because social/rating placement is already planned there. No invented controls.
All6 panels must preserve same typography, same header height/controls, same content structure. Both themes alter colors only, never photo contents or geometry. White/nv body area must have enough space to show every supplied fact. Use variable natural content length, don't reduce text to fit.

ENTITY TYPE ШОУ. Sheet heading «Шоу · мобильная страница». TOC «О шоу», «Формат», «Участники», «Выпуски»; first active. Breadcrumbs «Главная / Шоу / [title]».
COLUMN1 PORTRAIT: atlas cell7, ORIGINAL528x786 PINK poster «ЧУВСТВО ЮМОРА» featuring Виктор Васильев. PHOTO188px WIDE x280px HIGH in390pxpanel: clearly narrower than landscape. Preserve ALL original lettering including bottom, full poster no crop. Title «Чувство юмора». Tags «Чувство юмора», «Виктор Васильев». Facts «Статус шоу» → «Завершено»; «Количество выпусков» → «4»; «Дата премьеры» → «17 мая 2014 года».
COLUMN2 LANDSCAPE: atlas cell8, ORIGINAL700x400 BLUE poster goldmicrophone and lettering «ОТКРЫТЫЙ МИКРОФОН». PHOTO358x205, across fulltextwidth, unchangedwidecomposition. Title «Открытый микрофон». Tags «Открытый микрофон», «Юлия Ахмедова». Facts «Статус шоу» → «Завершено»; «Количество сезонов» → «7»; «Количество выпусков» → «133»; «Дата премьеры» → «27 января 2017 года».
COLUMN3 SQUARE: atlas cell9, ORIGINAL1080x1080 poster «ТЕОРИЯ», bearded manbetween2women. PHOTO240x240 centered, about2/3 ofpanelwidth, NOTfull358pxwidth. Title «Теория». Tags «Теория», «Марина Федункив». Facts «Статус шоу» → «Выходит»; «Ведущие» → «Марина Федункив, Наталья Краснова, Марк Бартон»; «Количество сезонов» → «1»; «Количество выпусков» → «4»; «Хронометраж» → «42 минуты». Host list wraps into tallfactrow; don'ttruncate and don'treducefont.
Six panels same390px logicalwidth, SAME IMAGE SIZE AND SAME TYPOGRAPHIC SCALE IN BOTH THEMES. The source images don't grow/shrink between light/dark. No need line up table tops acrosscolumns orstretch shorttables. Row2 dark pagefragments haveequal allowedheight asrow1 light, never compressedtohalfheight. Stop fragments aftercompletefacts. Don'tplace headingsalongsidephoto. Avoid any exaggerated cardrounding orcreambackground.
```
