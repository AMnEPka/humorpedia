# Оформление опросов: промпты

Встроенный ImageGen. Три направления, четвёртый вызов — исправление второго: возвращён вопрос в закрытом состоянии. Фактический показ: полосы → карточки → вопрос на полях → уточнённые карточки. Выбор по направлениям:1 — полосы,2 — уточнённые карточки,3 — вопрос на полях.

Общие приложенные референсы:

- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/04-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/controls/01-both.png`
- `C:/Users/rdp6126443.gmail.com/.codex/worktrees/humorpedia-release-p0-p3/humorpedia/docs/design/p4-text-2026-11-08/tables/02-both.png`

## stripes

```text
Create a realistic HUMORPEDIA poll COMPONENT DESIGN SHEET, not a whole website, not a dashboard. Existing encyclopedia visual system is already approved. Explore ONE coherent direction described below, across ALL requested states and breakpoints. The3 references are actual approved typography, controls and stripedtables. Use those constraints, do not copy specimen toolbar or unrelatedcontent.
Current date2026-11-10. The supplied poll question/options/counts come from local archived public content. OPEN/votedstates are design simulations, not an assertion that this historical poll is live. A quiet outside-the-component sheetfootnote must say «Состояния показаны на архивном примере».
EXACT MATRIX:12 poll components in4rows×3columns. Columns: «Выбор ответа» / «После голосования» / «Опрос закрыт». Rows: «Десктоп · светлая» / «Десктоп · тёмная» / «Мобильный · светлая» / «Мобильный · тёмная». ONE image, ONE design language, these are states notnewdirections. Targetsheet1800x2200; desktopcomponentwidth520 logicalpx, mobile390 logicalpx, mobile visiblynarrower andcenteredwithinitscolumn. No phone hardware, no siteheader, nofakebrowserchrome. Enoughverticalspace foreachcompletepoll. Use compact descriptive sheettitle, no optionnumber.
STYLE: Medeo-like humanist sans matchingreference. Question22/28px, option17/25px, secondary14/20, values16/22 bold andrightaligned. Light purewhite #FFFFFF, navytext #003F5D; dark deepnavy #0C2032, offwhite text, secondarybluegray; orange #FF8B00. No cream background, no playfulchildren'sUI, no gradients/shadows, onlysmall5pxcornerradius. Primarybutton orange withNAVYlabel «Проголосовать»,44pxhigh, sameapprovedbuttonstyle. Avoidoverdecorating outsidecomponent. Readingandclearcomparisonfirst.
FUNCTIONAL SEMANTICS: all4rows show SAME poll andSAME states.
CHOICE(column1): question, subtleinstruction «Один вариант ответа», allanswers with clearRADIOcontrols; SECOND answer shown selected (orange radio/selectioncue). Separate «Проголосовать» button belowoptions. Choosinganansweralone doesNOTsubmitit. ABSOLUTELY NO percentages, vote counts, resultbars, winners, or «Посмотреть результаты» link beforevote. Don't showresultsundera disabledlayer. No accounts/login/registerprompt.
AFTERVOTE(column2): SAMEquestion andalloptions in ORIGINAL EDITORIALORDER, compactconfirmation «Голос учтён». Replacechoicecontrolswith read-onlyresults. Show eachlabel, accuratepercentandvotecount, andproportionalbar; smalltext/check «Ваш выбор» ontheSECOND answer. Thispersonalmarker isNOT «Победитель», notred/green right/wrong, no trophy. Mostpopularoption canhaveboldvalue but MUSTnotstealpersonalmarker. Totalvotesbelow. No Vote/Changevote/Repeatvote button.
CLOSED(column3): SAMEquestion andhistoricalresults/alloptions,sameexactpercent/counts; small lockicon/status «Опрос закрыт» and shortnote «Голосование завершено». Totalbelow. NO radios, NO vote button (not even disabled), NO personalchoice marker for anonymousarchivevisitor, NO registration CTA.
For allresultbars use same0–100%baseline and accurateproportions; don't makeleadingvaluefill100%unlessactual100. Never sort/reorderoptions betweenstates. Keep numberformatconsistentdecimalcomma. Actualcountsfrombrief unchanged, roundingasprovided. Fulloptionlabelsvisible; onmobilelonglabelwraps withnumberinaseparaterightalignedareaifneeded, nohorizontalpageoverflow. Touchrowsatleast44px. Dark/lightchangecolorsonly, notstructureorcounts.
The user is choosing component visual treatment. Allbehavior above is fixed. Do not alter pageUX, pollquestionlogic, voteprivacy, or closedstate to create variety. Do not addresultpreview, shareCTA, quizfeedback, ratingsmiley, charts unrelatedtodata oradvertising.

EXACT ARCHIVED POLL DATA, identical in all12panels:
Question «Кто выиграет Высшую лигу КВН 2024 года?»
Originaloptionorder:
1 «Атомная сборная» —1голос —4,3%
2 «Ровеньки» —1голос —4,3%
3 «Флэш-Рояль» —12голосов —52,2%
4 «Другая команда» —9голосов —39,1%
Total «Всего голосов: 23».
Choicecolumn secondoption «Ровеньки» SELECTED, with no numbers/results. Aftervotecolumn only«Ровеньки»has«Ваш выбор»annotation. ClosedcolumnhasNOyourchoice.
Results remain1,1,12,9 inalllight/dark/mobile/desktop; don'taddademovote. Percentagebars4.3%,4.3%,52.2%,39.1%ofsamefullwidth. ThefirsttwoareVERYshort, thirdjustoverhalf, fourthunderhalf. Percentagesroundto99.9, don'tchange39.1to39.2. Smalloutsidefootnote «Архивный пример · 23 голоса · проценты округлены». OPEN/votedstatesvisuallysimulatedonly; footer«Состояния показаны на архивном примере»alreadyrequired.
DIRECTION NAME «Полосы». Editorialdense/listbased, closest toapprovedstripedtables. Questionabove singlecolumn answers. No outercardborder; smallorange dashabove question. Choices4fullwidth horizontalrows, alternatingwhite/palebluegray(light) ornavy/slightlylighternavy(dark), finehorizontaldividers; radioleft, fulltextinmiddle. Selectedsecondroworangeleftruleandfilledradio, subtleorangetintonlythatrow. PrimaryVote belowleft desktop/fullwidthmobile.
Voted/closed: preserve4striperowsandoptionorder. Eachrowcontainslabelatleft, percentageboldright, countsmallerbesideit; a THIN4–5px progressbar underneath labelinsideeachrow. Neutralbluebars; selectedsecondroworangebar+separatevisible«Ваш выбор»checkannotation inVOTEDonly. Lowest/longestbarsareproportional, no100%fakeleader. Totalsinquietfooter, nosecondbutton.
Mobile has sameonecolumn list,width390withcomfortablewrap. Distinctfromcardgrid: contiguousstripedrows, noseparatelyroundedanswercards. Sheettitle«Полосы», nooptionnumber.
```

## cards

```text
Create a realistic HUMORPEDIA poll COMPONENT DESIGN SHEET, not a whole website, not a dashboard. Existing encyclopedia visual system is already approved. Explore ONE coherent direction described below, across ALL requested states and breakpoints. The3 references are actual approved typography, controls and stripedtables. Use those constraints, do not copy specimen toolbar or unrelatedcontent.
Current date2026-11-10. The supplied poll question/options/counts come from local archived public content. OPEN/votedstates are design simulations, not an assertion that this historical poll is live. A quiet outside-the-component sheetfootnote must say «Состояния показаны на архивном примере».
EXACT MATRIX:12 poll components in4rows×3columns. Columns: «Выбор ответа» / «После голосования» / «Опрос закрыт». Rows: «Десктоп · светлая» / «Десктоп · тёмная» / «Мобильный · светлая» / «Мобильный · тёмная». ONE image, ONE design language, these are states notnewdirections. Targetsheet1800x2200; desktopcomponentwidth520 logicalpx, mobile390 logicalpx, mobile visiblynarrower andcenteredwithinitscolumn. No phone hardware, no siteheader, nofakebrowserchrome. Enoughverticalspace foreachcompletepoll. Use compact descriptive sheettitle, no optionnumber.
STYLE: Medeo-like humanist sans matchingreference. Question22/28px, option17/25px, secondary14/20, values16/22 bold andrightaligned. Light purewhite #FFFFFF, navytext #003F5D; dark deepnavy #0C2032, offwhite text, secondarybluegray; orange #FF8B00. No cream background, no playfulchildren'sUI, no gradients/shadows, onlysmall5pxcornerradius. Primarybutton orange withNAVYlabel «Проголосовать»,44pxhigh, sameapprovedbuttonstyle. Avoidoverdecorating outsidecomponent. Readingandclearcomparisonfirst.
FUNCTIONAL SEMANTICS: all4rows show SAME poll andSAME states.
CHOICE(column1): question, subtleinstruction «Один вариант ответа», allanswers with clearRADIOcontrols; SECOND answer shown selected (orange radio/selectioncue). Separate «Проголосовать» button belowoptions. Choosinganansweralone doesNOTsubmitit. ABSOLUTELY NO percentages, vote counts, resultbars, winners, or «Посмотреть результаты» link beforevote. Don't showresultsundera disabledlayer. No accounts/login/registerprompt.
AFTERVOTE(column2): SAMEquestion andalloptions in ORIGINAL EDITORIALORDER, compactconfirmation «Голос учтён». Replacechoicecontrolswith read-onlyresults. Show eachlabel, accuratepercentandvotecount, andproportionalbar; smalltext/check «Ваш выбор» ontheSECOND answer. Thispersonalmarker isNOT «Победитель», notred/green right/wrong, no trophy. Mostpopularoption canhaveboldvalue but MUSTnotstealpersonalmarker. Totalvotesbelow. No Vote/Changevote/Repeatvote button.
CLOSED(column3): SAMEquestion andhistoricalresults/alloptions,sameexactpercent/counts; small lockicon/status «Опрос закрыт» and shortnote «Голосование завершено». Totalbelow. NO radios, NO vote button (not even disabled), NO personalchoice marker for anonymousarchivevisitor, NO registration CTA.
For allresultbars use same0–100%baseline and accurateproportions; don't makeleadingvaluefill100%unlessactual100. Never sort/reorderoptions betweenstates. Keep numberformatconsistentdecimalcomma. Actualcountsfrombrief unchanged, roundingasprovided. Fulloptionlabelsvisible; onmobilelonglabelwraps withnumberinaseparaterightalignedareaifneeded, nohorizontalpageoverflow. Touchrowsatleast44px. Dark/lightchangecolorsonly, notstructureorcounts.
The user is choosing component visual treatment. Allbehavior above is fixed. Do not alter pageUX, pollquestionlogic, voteprivacy, or closedstate to create variety. Do not addresultpreview, shareCTA, quizfeedback, ratingsmiley, charts unrelatedtodata oradvertising.

EXACT ARCHIVED POLL DATA, identical in all12panels:
Question «Кто выиграет Высшую лигу КВН 2024 года?»
Originaloptionorder:
1 «Атомная сборная» —1голос —4,3%
2 «Ровеньки» —1голос —4,3%
3 «Флэш-Рояль» —12голосов —52,2%
4 «Другая команда» —9голосов —39,1%
Total «Всего голосов: 23».
Choicecolumn secondoption «Ровеньки» SELECTED, with no numbers/results. Aftervotecolumn only«Ровеньки»has«Ваш выбор»annotation. ClosedcolumnhasNOyourchoice.
Results remain1,1,12,9 inalllight/dark/mobile/desktop; don'taddademovote. Percentagebars4.3%,4.3%,52.2%,39.1%ofsamefullwidth. ThefirsttwoareVERYshort, thirdjustoverhalf, fourthunderhalf. Percentagesroundto99.9, don'tchange39.1to39.2. Smalloutsidefootnote «Архивный пример · 23 голоса · проценты округлены». OPEN/votedstatesvisuallysimulatedonly; footer«Состояния показаны на архивном примере»alreadyrequired.
DIRECTION NAME «Карточки ответов». Thismustlookvisiblydifferentfromstripedtable/list: answersareindividualseparatedsmallroundedtiles, 2COLUMNS×2ROWS ONDESKTOP. Fixededitorialreadingorder lefttorightthen topbottom: Атомнаясборная / Ровеньки / Флэш-Рояль / Другаякоманда.
Questionfullwidthabovegrid. Eachchoicetilehasclear radioattopleft, fullanswerlabel below/beside, modestpadding, radius5px thinbluegrayborder. SelectedSECONDtileorangeborder+orangefilledradio+subtleorangetint. Noalternatingstripes. PrimaryVote belowgrid,leftdesktop.
ON MOBILE strictlyONECOLUMNof4 compactanswercardswithradioleftandtextbeside, not2×2squeezed. Vote buttonfullwidth.
Aftervote/closeddesktopkeep2×2 tilepositions, replacingradiowithprominentpercentnearcardtop, answername andsmallvotecount, andTHIN accurateprogressbaracrosscardbottom. AFTERVOTEsecondcardorangedgeandtext«Ваш выбор» only; othercardshaveneutralbluegrayborders. CLOSEDall4cardsneutralborders/bars, evensecondanswer—NO orangehighlightofРовеньки. Closurestatusabovegrid, totalsbelow.
Mobile resultsreadas4stackedcards, labelleftandpercentright/countbelow, barsatbottom. Everycardtall enoughforlabel+values+yourchoice whenapplicable, nottinytext. Nochartsoutsidecards, noimages/iconsrepresentingteams, no winnercrown.
Paletteandquestionfontremainapproved. Samecounts/noextraresultbeforevote. THE GRID AND SEPARATECARDS ARE THE PRIMARY DIFFERENTIATOR; do not turn desktopinto4stripedrows. Targetsheet1800x2300 ifneededtofit all12completecomponents. Sheettitle«Карточки ответов», nooptionnumber.
```

## editorial

```text
Create a realistic HUMORPEDIA poll COMPONENT DESIGN SHEET, not a whole website, not a dashboard. Existing encyclopedia visual system is already approved. Explore ONE coherent direction described below, across ALL requested states and breakpoints. The3 references are actual approved typography, controls and stripedtables. Use those constraints, do not copy specimen toolbar or unrelatedcontent.
Current date2026-11-10. The supplied poll question/options/counts come from local archived public content. OPEN/votedstates are design simulations, not an assertion that this historical poll is live. A quiet outside-the-component sheetfootnote must say «Состояния показаны на архивном примере».
EXACT MATRIX:12 poll components in4rows×3columns. Columns: «Выбор ответа» / «После голосования» / «Опрос закрыт». Rows: «Десктоп · светлая» / «Десктоп · тёмная» / «Мобильный · светлая» / «Мобильный · тёмная». ONE image, ONE design language, these are states notnewdirections. Targetsheet1800x2200; desktopcomponentwidth520 logicalpx, mobile390 logicalpx, mobile visiblynarrower andcenteredwithinitscolumn. No phone hardware, no siteheader, nofakebrowserchrome. Enoughverticalspace foreachcompletepoll. Use compact descriptive sheettitle, no optionnumber.
STYLE: Medeo-like humanist sans matchingreference. Question22/28px, option17/25px, secondary14/20, values16/22 bold andrightaligned. Light purewhite #FFFFFF, navytext #003F5D; dark deepnavy #0C2032, offwhite text, secondarybluegray; orange #FF8B00. No cream background, no playfulchildren'sUI, no gradients/shadows, onlysmall5pxcornerradius. Primarybutton orange withNAVYlabel «Проголосовать»,44pxhigh, sameapprovedbuttonstyle. Avoidoverdecorating outsidecomponent. Readingandclearcomparisonfirst.
FUNCTIONAL SEMANTICS: all4rows show SAME poll andSAME states.
CHOICE(column1): question, subtleinstruction «Один вариант ответа», allanswers with clearRADIOcontrols; SECOND answer shown selected (orange radio/selectioncue). Separate «Проголосовать» button belowoptions. Choosinganansweralone doesNOTsubmitit. ABSOLUTELY NO percentages, vote counts, resultbars, winners, or «Посмотреть результаты» link beforevote. Don't showresultsundera disabledlayer. No accounts/login/registerprompt.
AFTERVOTE(column2): SAMEquestion andalloptions in ORIGINAL EDITORIALORDER, compactconfirmation «Голос учтён». Replacechoicecontrolswith read-onlyresults. Show eachlabel, accuratepercentandvotecount, andproportionalbar; smalltext/check «Ваш выбор» ontheSECOND answer. Thispersonalmarker isNOT «Победитель», notred/green right/wrong, no trophy. Mostpopularoption canhaveboldvalue but MUSTnotstealpersonalmarker. Totalvotesbelow. No Vote/Changevote/Repeatvote button.
CLOSED(column3): SAMEquestion andhistoricalresults/alloptions,sameexactpercent/counts; small lockicon/status «Опрос закрыт» and shortnote «Голосование завершено». Totalbelow. NO radios, NO vote button (not even disabled), NO personalchoice marker for anonymousarchivevisitor, NO registration CTA.
For allresultbars use same0–100%baseline and accurateproportions; don't makeleadingvaluefill100%unlessactual100. Never sort/reorderoptions betweenstates. Keep numberformatconsistentdecimalcomma. Actualcountsfrombrief unchanged, roundingasprovided. Fulloptionlabelsvisible; onmobilelonglabelwraps withnumberinaseparaterightalignedareaifneeded, nohorizontalpageoverflow. Touchrowsatleast44px. Dark/lightchangecolorsonly, notstructureorcounts.
The user is choosing component visual treatment. Allbehavior above is fixed. Do not alter pageUX, pollquestionlogic, voteprivacy, or closedstate to create variety. Do not addresultpreview, shareCTA, quizfeedback, ratingsmiley, charts unrelatedtodata oradvertising.

EXACT ARCHIVED POLL DATA, identical in all12panels:
Question «Кто выиграет Высшую лигу КВН 2024 года?»
Originaloptionorder:
1 «Атомная сборная» —1голос —4,3%
2 «Ровеньки» —1голос —4,3%
3 «Флэш-Рояль» —12голосов —52,2%
4 «Другая команда» —9голосов —39,1%
Total «Всего голосов: 23».
Choicecolumn secondoption «Ровеньки» SELECTED, with no numbers/results. Aftervotecolumn only«Ровеньки»has«Ваш выбор»annotation. ClosedcolumnhasNOyourchoice.
Results remain1,1,12,9 inalllight/dark/mobile/desktop; don'taddademovote. Percentagebars4.3%,4.3%,52.2%,39.1%ofsamefullwidth. ThefirsttwoareVERYshort, thirdjustoverhalf, fourthunderhalf. Percentagesroundto99.9, don'tchange39.1to39.2. Smalloutsidefootnote «Архивный пример · 23 голоса · проценты округлены». OPEN/votedstatesvisuallysimulatedonly; footer«Состояния показаны на архивном примере»alreadyrequired.
DIRECTION NAME «Вопрос на полях». VisiblydifferentCOMPOSITION, editorialopenlayout with NOouterbox, NOstripedrows, NOanswercardgrid.
DESKTOP component splits into TWOAREAS: LEFT~35% aneditorialquestioncolumn withshortorangeverticalaccentline, QUESTIONfullywritten in22px Medeo andsmallstateinstruction/confirmation/closedstatusbelow; RIGHT~65% holdsanswerlistorresults. Treatdesktopcomponentsas600pxwideifneeded. The question mustremainpresent inALL12panelsincludingclosed; don'treplaceitwithonly«Опросзакрыт».
CHOICE:rightarea4plaintextanswerrowswithradioleft andfinebaseline separators ONLY, nofills; selectedsecondrowradioorange andanswerlabelbold withsmallorangeleftrule. Vote buttonbelowrightarea. Leftquestioncolumnhas«Одинвариантответа».
VOTED:rightarea4openresultrows, namesleft, prominentpercentright, votecountundername, singlefineaccuratebarbeloweach. No boundingboxes/zebras. Selectedsecondrowhasdiscreteorange«Вашвыбор»check; otherbarsneutralblue. Confirmation«Голосучтён»underquestionleft. Totalbelowrightresults.
CLOSED: questionSTILLVISIBLEinleftarea, lock+«Опросзакрыт»and«Голосованиезавершено»underquestion, rightread-only4resultsneutralbars(allincludingРовеньки), totalbelow. No personalmarker/noVote.
MOBILE stacksLEFTquestionarea ABOVE answer/resultarea, preservingorangeverticalaccentbesidequestion; onecolumn4openrows, fullwidthVoteonlyforchoice. Letlongquestionwrapinto3linesifneeded; do NOTshrinkfont. Spaciousrhythm8–12pxaroundrowsbutcompact, nohugeemptyvoid.
Use separate sidequestionarea in EVERY desktop state, includingdark. Mobilemustvisiblyshowdifferentstackedcomposition, notminiaturedesktop.
Sameapprovedbuttons/colors/fontsandallarchivevalues. Keep allfourrowsandthreecolumns ofsheet, target2000x2200. Sheettitle«Вопрос на полях», nooptionnumber.
```

## Уточнение второго направления

Референс редактирования: `C:\Users\rdp6126443.gmail.com\.codex\generated_images\01a1b18d-8b6d-7cb3-a78a-52a1c2bb5732\exec-57ccda59-19e8-4b49-837c-82bbb737a0b5.png`

```text
TARGETED EDIT ONLY to attached HUMORPEDIA «Карточки ответов» sheet. Keep the SAME THREE-COLUMN × FOUR-ROW matrix, all desktop2×2 answergrids, mobileone-columncards, exactnumbers andapprovedcolors/buttons. Do NOTredesign it. This is a correction oftheSECOND direction, notafourthoption.
Fix ONLY the THIRD COLUMN «Опрос закрыт» in ALLFOURROWS: The question is missing. ADD THE COMPLETE QUESTION «Кто выиграет Высшую лигу КВН 2024 года?» as the headerofEACHclosedpollcomponent, above locklabel«Опрос закрыт» andnote«Голосование завершено». Samefont,size,contentwidthandwrapping as question in corresponding first/secondcolumn. Do NOTremove lock/status/answercards/totals tofit. Increaseclosedcomponentheight asneeded oruseexistingtopblankspace, preservinglegibility. The closedcardMUSTself-contain questionandresults. Keepall4answers andvalues: Атомнаясборная1(4,3%),Ровеньки1(4,3%),Флэш-Рояль12(52,2%),Другаякоманда9(39,1%),total23. NO votecontrols orpersonalchoice inclosed. Keep originaleditorialorder. Nootherdatamodifications.
FirsttwoSTATEcolumns stay unchanged, includingsecondanswerselected and«Вашвыбор»aftervote. Noresultspreviewbeforevote.
Maintain labelswritteninsheet«Десктоп·светлая»,«Десктоп·тёмная»,«Мобильный·светлая»,«Мобильный·тёмная». All12examplesvisible, mobilefullwidthanswers, desktop2×2. Title «Карточки ответов · уточнение». Notnewoptionnumber. Target1800x2400 toallowlegiblecompleteclosedquestions. No phonehardware. Source ismainreference; sourcefont/color arealreadyapproved. Preserve outsidearchivefootnotes.
```
