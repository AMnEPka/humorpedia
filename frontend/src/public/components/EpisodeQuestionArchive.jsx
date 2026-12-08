import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent } from '@/components/ui/card';
import { publicApi } from '../utils/api';

const PAGE_SIZE = 20;
const plurals = new Intl.PluralRules('ru');
const counted = (number, forms) => `${number} ${forms[plurals.select(number)] || forms.other}`;

function guestLink(value) {
  if (typeof value !== 'string' || /[\u0000-\u001f\u007f\\]/.test(value)) return null;
  return /^\/(?!\/)/.test(value) || /^https:\/\//i.test(value) ? value : null;
}

function timeLabel(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) return '';
  const value = Math.max(0, Math.floor(Number(seconds)));
  return `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
}

function Question({ question }) {
  const time = [timeLabel(question.start_seconds), timeLabel(question.end_seconds)].filter(Boolean).join('–');
  return (
    <li className="rounded-md border p-3">
      <p className="font-medium">{question.text}</p>
      {question.text_kind === 'reconstruction' && <p className="text-sm text-muted-foreground">Реконструкция вопроса, подтверждённая редактором</p>}
      {time && <p className="mt-1 text-sm text-muted-foreground">Фрагмент видео: {time}</p>}
      <details className="mt-2">
        <summary className="w-fit cursor-pointer rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Показать ответ</summary>
        <p className="mt-2 whitespace-pre-wrap">{question.answer == null ? 'Ответ в архиве не указан' : question.answer}</p>
      </details>
    </li>
  );
}

export default function EpisodeQuestionArchive({ archiveKey, title }) {
  const [search, setSearch] = useState('');
  const [skip, setSkip] = useState(0);
  const [data, setData] = useState({ episodes: [], total: 0 });
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState('');
  const listRequestRef = useRef(0);
  const detailRequestRef = useRef(0);

  useEffect(() => {
    let active = true;
    const requestId = ++listRequestRef.current;
    setLoading(true);
    setError('');
    const load = async () => {
      try {
        const { data: result } = await publicApi.getEpisodeArchive(archiveKey, { search, skip, limit: PAGE_SIZE });
        if (active && listRequestRef.current === requestId) setData(result);
      } catch {
        if (active && listRequestRef.current === requestId) {
          setError('Не удалось загрузить архив. Попробуйте обновить страницу.');
          setData({ episodes: [], total: 0 });
        }
      } finally {
        if (active && listRequestRef.current === requestId) setLoading(false);
      }
    };
    const timer = search ? setTimeout(load, 250) : null;
    if (!search) load();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [archiveKey, search, skip]);

  useEffect(() => {
    detailRequestRef.current += 1;
    setSelected(null);
    setDetailLoading(false);
    setError('');
    return () => { detailRequestRef.current += 1; };
  }, [archiveKey]);

  const openEpisode = async (id) => {
    const requestId = ++detailRequestRef.current;
    setSelected(null);
    setDetailLoading(true);
    setError('');
    try {
      const { data: result } = await publicApi.getShowEpisode(id);
      if (detailRequestRef.current === requestId) setSelected(result);
    } catch {
      if (detailRequestRef.current === requestId) setError('Не удалось загрузить выпуск. Попробуйте выбрать его ещё раз.');
    } finally {
      if (detailRequestRef.current === requestId) setDetailLoading(false);
    }
  };

  const grouped = (selected?.questions || []).reduce((groups, question) => {
    const key = question.round === 'extra' ? 'extra' : 'main';
    groups[key].push(question);
    return groups;
  }, { main: [], extra: [] });

  return (
    <section className="space-y-4" aria-labelledby={`episode-archive-${archiveKey}`}>
      <h2 id={`episode-archive-${archiveKey}`} className="text-2xl font-bold">{title || data.title}</h2>
      <label className="block max-w-xl space-y-1">
        <span className="text-sm font-medium">Поиск по выпускам</span>
        <Input aria-label="Поиск по выпускам" type="search" value={search} onChange={event => { setSearch(event.target.value); setSkip(0); }} placeholder="Гость, номер или вопрос" />
      </label>

      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {loading ? <p role="status">Загружаем выпуски…</p> : data.episodes?.length ? (
        <div className="grid gap-4 lg:grid-cols-[minmax(16rem,0.8fr)_minmax(0,1.2fr)]">
          <div className="space-y-2" aria-label="Список выпусков">
            {data.episodes.map(item => (
              <Button
                key={item.id}
                type="button"
                variant={selected?.id === item.id ? 'default' : 'outline'}
                aria-pressed={selected?.id === item.id}
                className="h-auto w-full justify-start whitespace-normal py-3 text-left"
                onClick={() => openEpisode(item.id)}
              >
                <span>Выпуск {item.episode_number ?? 'без номера'}</span>
                {item.guest && <span className="ml-1">· {item.guest}</span>}
                <span className="ml-auto text-xs">{counted(item.question_count, {one: 'вопрос', few: 'вопроса', other: 'вопросов'})}</span>
              </Button>
            ))}
            <div className="flex justify-between gap-2 pt-1">
              <Button type="button" variant="outline" disabled={skip === 0 || loading} onClick={() => setSkip(Math.max(0, skip - PAGE_SIZE))}>Назад</Button>
              <span className="self-center text-sm">{counted(data.total, {one: 'выпуск', few: 'выпуска', other: 'выпусков'})}</span>
              <Button type="button" variant="outline" disabled={skip + PAGE_SIZE >= data.total || loading} onClick={() => setSkip(skip + PAGE_SIZE)}>Далее</Button>
            </div>
          </div>

          {detailLoading ? <p role="status">Загружаем выпуск…</p> : selected ? (
            <Card>
              <CardContent className="space-y-4 p-4 sm:p-6">
                <div className="space-y-1">
                  <h3 className="text-xl font-semibold">Выпуск {selected.episode_number ?? 'без номера'}{selected.guest && <> · {guestLink(selected.guest_url) ? <a className="text-blue-700 underline" href={guestLink(selected.guest_url)}>{selected.guest}</a> : selected.guest}</>}</h3>
                  {selected.air_date && <p>{selected.air_date}</p>}
                  {selected.source_url && <a className="break-all text-blue-700 underline" href={selected.source_url} target="_blank" rel="noreferrer">Источник выпуска</a>}
                </div>
                {!selected.questions?.length && <p className="text-muted-foreground">В исходном архиве вопросы этого выпуска не заполнены.</p>}
                {grouped.main.length > 0 && <section className="space-y-2"><h4 className="text-lg font-semibold">Основной раунд</h4><ol className="space-y-2">{grouped.main.map(question => <Question key={question.id || `${question.round}-${question.order}`} question={question} />)}</ol></section>}
                {grouped.extra.length > 0 && <section className="space-y-2"><h4 className="text-lg font-semibold">Дополнительный раунд</h4><ol className="space-y-2">{grouped.extra.map(question => <Question key={question.id || `${question.round}-${question.order}`} question={question} />)}</ol></section>}
              </CardContent>
            </Card>
          ) : <p className="rounded-md border p-4 text-muted-foreground">Выберите выпуск, чтобы посмотреть вопросы и ответы.</p>}
        </div>
      ) : <p className="rounded-md border p-4 text-muted-foreground">{search ? 'По запросу ничего не найдено.' : 'В архиве пока нет опубликованных выпусков.'}</p>}
    </section>
  );
}
