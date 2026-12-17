import HomepageUpdatesEditor from './HomepageUpdatesEditor';
import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { getErrorMessage, homepageApi } from '../utils/api';

const cardLabels = { team: 'Команда КВН', person: 'Человек', show: 'Шоу', poll: 'Опрос', quiz: 'Квиз' };
const selectClass = 'w-full rounded-md border bg-background px-3 py-2 text-sm';

function MoveButtons({ label, index, count, onMove }) {
  return <div className="flex gap-1">
    <Button type="button" size="sm" variant="outline" aria-label={`Поднять ${label}`} disabled={index === 0} onClick={() => onMove(index, -1)}>↑</Button>
    <Button type="button" size="sm" variant="outline" aria-label={`Опустить ${label}`} disabled={index === count - 1} onClick={() => onMove(index, 1)}>↓</Button>
  </div>;
}

function move(items, index, step) {
  const next = [...items];
  [next[index], next[index + step]] = [next[index + step], next[index]];
  return next;
}

function Field({ label, value, onChange, maxLength = 90 }) {
  return <label className="block space-y-1.5">
    <span className="text-sm font-medium">{label}</span>
    <Input value={value || ''} maxLength={maxLength} onChange={event => onChange(event.target.value)} />
  </label>;
}

function Enabled({ label, checked, onChange }) {
  return <label className="flex items-center gap-2 text-sm">
    <input type="checkbox" checked={checked} onChange={event => onChange(event.target.checked)} />{label}
  </label>;
}

function Mode({ label, mode, onChange }) {
  return <label className="block space-y-1.5">
    <span className="text-sm font-medium">{label}</span>
    <select className={selectClass} value={mode} onChange={event => onChange(event.target.value)}>
      <option value="auto">Автоматически</option>
      <option value="manual">Вручную</option>
    </select>
  </label>;
}

function MaterialPicker({ kind, label, selected, catalog, onChoose }) {
  const searchId = useId();
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  async function search() {
    setBusy(true);
    setNotice('');
    try {
      const { data } = await homepageApi.options(kind, query.trim());
      setResults(data);
      if (!data.length) setNotice('Опубликованных материалов не найдено.');
    } catch (error) {
      setResults([]);
      setNotice(getErrorMessage(error, 'Поиск материалов не удался.'));
    } finally {
      setBusy(false);
    }
  }

  return <div className="space-y-2">
    {selected && <p className="text-sm">Выбрано: {catalog[selected] || selected}</p>}
    <label htmlFor={searchId} className="text-sm font-medium">{label}</label>
    <div className="flex gap-2">
      <Input id={searchId} value={query} maxLength={80} onChange={event => setQuery(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter' && !busy && query.trim().length >= 2) search(); }} />
      <Button type="button" variant="outline" disabled={busy || query.trim().length < 2} onClick={search}>Найти</Button>
    </div>
    <p className="text-sm" role="status">{busy ? 'Идёт поиск…' : notice}</p>
    {results.length > 0 && <ul className="space-y-1">
      {results.map(item => <li key={item.id}>
        <Button type="button" variant="outline" onClick={() => { onChoose(item); setResults([]); }}>
          {item.title}{item.path && <span className="text-muted-foreground"> · {item.path}</span>}
        </Button>
      </li>)}
    </ul>}
  </div>;
}

function FeedEditor({ kind, label, feed, setFeed, catalog, remember }) {
  const max = kind === 'news' ? 12 : 4;
  const set = (field, value) => setFeed({ ...feed, [field]: value });
  return <Card>
    <CardHeader><CardTitle>{label}</CardTitle></CardHeader>
    <CardContent className="space-y-4">
      <Enabled label={`Показывать блок «${label}»`} checked={feed.enabled} onChange={value => set('enabled', value)} />
      <Field label={`Заголовок блока «${label}»`} value={feed.title} onChange={value => set('title', value)} />
      <Field label={`Подпись ссылки блока «${label}»`} value={feed.more_label} onChange={value => set('more_label', value)} />
      <Mode label={`Подборка «${label}»`} mode={feed.mode} onChange={value => set('mode', value)} />
      {feed.mode === 'manual' && <>
        <ol className="space-y-2">
          {feed.ids.map((id, index) => <li key={id} className="flex flex-wrap items-center gap-2">
            <span className="grow">{catalog[id] || id}</span>
            <MoveButtons label={`материал ${index + 1}`} index={index} count={feed.ids.length} onMove={(item, step) => set('ids', move(feed.ids, item, step))} />
            <Button type="button" size="sm" variant="outline" onClick={() => set('ids', feed.ids.filter(item => item !== id))}>Убрать</Button>
          </li>)}
        </ol>
        {feed.ids.length < max && <MaterialPicker kind={kind} label={`Найти материал в блок «${label}»`} catalog={catalog}
          onChoose={item => { remember(item); if (!feed.ids.includes(item.id)) set('ids', [...feed.ids, item.id]); }} />}
      </>}
    </CardContent>
  </Card>;
}

export default function HomepageEditPage() {
  const [settings, setSettings] = useState(null);
  const [catalog, setCatalog] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let active = true;
    homepageApi.get().then(({ data }) => {
      if (!active) return;
      setSettings(data.settings);
      setCatalog(Object.fromEntries(data.selected.map(item => [item.id, item.title])));
    }, err => { if (active) setError(getErrorMessage(err, 'Не удалось загрузить главную.')); });
    return () => { active = false; };
  }, []);

  const set = (field, value) => setSettings(current => ({ ...current, [field]: value }));
  const remember = item => setCatalog(current => ({ ...current, [item.id]: item.title }));
  const setLink = (index, field, value) => set('links', settings.links.map((link, position) => position === index ? { ...link, [field]: value } : link));
  const setCard = (kind, field, value) => set('cards', settings.cards.map(card => card.kind === kind ? { ...card, [field]: value } : card));

  async function save() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const { data } = await homepageApi.save(settings);
      setSettings(data);
      setNotice('Главная сохранена.');
    } catch (err) {
      setError(getErrorMessage(err, 'Не удалось сохранить главную.'));
    } finally {
      setBusy(false);
    }
  }

  return <div className="space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-bold">Главная сайта</h1>
      <Button asChild variant="outline"><Link to="/" target="_blank" rel="noopener noreferrer">Открыть главную</Link></Button>
    </header>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {!settings && !error && <p role="status">Загружаем настройки…</p>}
    {settings && <fieldset disabled={busy} className="space-y-5">
      <Card>
        <CardHeader><CardTitle>Заголовок и ссылки на разделы</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <Field label="Заголовок главной" value={settings.title} onChange={value => set('title', value)} />
          {settings.links.map((link, index) => <div key={index} className="grid gap-2 rounded-md border p-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
            <Field label={`Подпись ссылки ${index + 1}`} value={link.label} onChange={value => setLink(index, 'label', value)} />
            <Field label={`Адрес ссылки ${index + 1}`} value={link.path} maxLength={300} onChange={value => setLink(index, 'path', value)} />
            <div className="flex gap-1">
              <MoveButtons label={`ссылку ${index + 1}`} index={index} count={settings.links.length} onMove={(item, step) => set('links', move(settings.links, item, step))} />
              <Button type="button" size="sm" variant="outline" onClick={() => set('links', settings.links.filter((_, position) => position !== index))}>Убрать ссылку</Button>
            </div>
          </div>)}
          <Button type="button" variant="outline" disabled={settings.links.length >= 12} onClick={() => set('links', [...settings.links, { label: '', path: '/' }])}>Добавить ссылку</Button>
        </CardContent>
      </Card>
      <FeedEditor kind="news" label="Новости" feed={settings.news} setFeed={value => set('news', value)} catalog={catalog} remember={remember} />
      <FeedEditor kind="articles" label="Статьи" feed={settings.articles} setFeed={value => set('articles', value)} catalog={catalog} remember={remember} />
      <Card>
        <CardHeader><CardTitle>Наугад</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <Enabled label="Показывать блок «Наугад»" checked={settings.random_enabled} onChange={value => set('random_enabled', value)} />
          <Field label="Заголовок блока «Наугад»" value={settings.random_title} onChange={value => set('random_title', value)} />
          {settings.cards.map((card, index) => <div className="space-y-3 rounded-md border p-3" key={card.kind}>
            <div className="flex items-center justify-between gap-2">
              <Enabled label={`Показывать карточку «${cardLabels[card.kind]}»`} checked={card.enabled} onChange={value => setCard(card.kind, 'enabled', value)} />
              <MoveButtons label={`карточку «${cardLabels[card.kind]}»`} index={index} count={settings.cards.length} onMove={(item, step) => set('cards', move(settings.cards, item, step))} />
            </div>
            <Field label={`Подпись карточки «${cardLabels[card.kind]}»`} value={card.label} onChange={value => setCard(card.kind, 'label', value || null)} />
            <Mode label={`Режим карточки «${cardLabels[card.kind]}»`} mode={card.mode} onChange={value => setCard(card.kind, 'mode', value)} />
            {card.mode === 'manual' && <MaterialPicker kind={card.kind} label={`Найти для карточки «${cardLabels[card.kind]}»`} catalog={catalog}
              selected={card.selected_id} onChoose={item => { remember(item); setCard(card.kind, 'selected_id', item.id); }} />}
          </div>)}
          <p className="text-sm text-muted-foreground">Для ручного опроса откройте голосование и включите показ на главной в редакторе опроса.</p>
        </CardContent>
      </Card>
      <Button type="button" disabled={busy} onClick={save}>{busy ? 'Сохраняем…' : 'Сохранить главную'}</Button>
      <p role="status">{notice}</p>
    </fieldset>}
    <HomepageUpdatesEditor />
  </div>;
}
