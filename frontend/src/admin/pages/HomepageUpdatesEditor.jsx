import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { getErrorMessage, homepageApi } from '../utils/api';

const kinds = { person: 'Человек', team: 'Команда КВН', show: 'Шоу', kvn: 'КВН' };
const statuses = { pending: 'Ждут подтверждения', approved: 'Подтверждённые', hidden: 'Скрытые', all: 'Все предложения' };
const selectClass = 'rounded-md border bg-background px-3 py-2 text-sm';
const dates = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Europe/Moscow' });

export default function HomepageUpdatesEditor() {
  const [items, setItems] = useState([]);
  const [status, setStatus] = useState('pending');
  const [drafts, setDrafts] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [kind, setKind] = useState('person');
  const [query, setQuery] = useState('');
  const [options, setOptions] = useState([]);
  const [selected, setSelected] = useState(null);
  const [reason, setReason] = useState('');
  const [at, setAt] = useState('');
  const revision = useRef(0);
  useEffect(() => {
    let active = true;
    const token = ++revision.current;
    homepageApi.updates(status).then(({ data }) => {
      if (active && token === revision.current) setItems(data.items);
    }, err => { if (active) setError(getErrorMessage(err, 'Не удалось загрузить предложения.')); });
    return () => { active = false; };
  }, [status]);
  async function refresh(filter = status) {
    const token = ++revision.current;
    const { data } = await homepageApi.updates(filter);
    if (token === revision.current) setItems(data.items);
  }
  async function decide(item, decision) {
    setBusy(true); setError(''); setNotice('');
    try {
      await homepageApi.decideUpdate(item.id, { expected_revision: item.revision, decision, ...(decision === 'approve' ? { reason: drafts[item.id] ?? item.reason } : {}) });
      await refresh();
      setNotice(decision === 'approve' ? 'Правка подтверждена для главной.' : 'Предложение скрыто.');
    } catch (err) { setError(getErrorMessage(err, 'Решение не сохранено. Обновите список и проверьте страницу.')); }
    finally { setBusy(false); }
  }
  async function search() {
    setBusy(true); setError('');
    try { const { data } = await homepageApi.updateOptions(kind, query.trim()); setOptions(data); if (!data.length) setNotice('Опубликованных страниц не найдено.'); }
    catch (err) { setError(getErrorMessage(err, 'Поиск не удался.')); }
    finally { setBusy(false); }
  }
  async function add() {
    setBusy(true); setError(''); setNotice('');
    try {
      await homepageApi.addUpdate({ kind, page_id: selected.id, reason: reason.trim(), changed_at: new Date(at + (at.length === 16 ? ':00+03:00' : '+03:00')).toISOString() });
      setStatus('pending'); await refresh('pending');
      setSelected(null); setReason(''); setAt(''); setOptions([]);
      setNotice('Предложение добавлено. Для показа на главной подтвердите его в списке.');
    } catch (err) { setError(getErrorMessage(err, 'Предложение не добавлено.')); }
    finally { setBusy(false); }
  }
  return <Card id="recent-updates" className="scroll-mt-24">
    <CardHeader><CardTitle>Недавно обновлено</CardTitle></CardHeader>
    <CardContent className="space-y-5">
      <p className="text-sm text-muted-foreground">На главную попадают только подтверждённые правки: до четырёх разных опубликованных страниц за последние 30 дней. Дата подтверждения не меняет дату правки. При нескольких подтверждениях одной страницы показывается последняя не скрытая запись. Сохранение страницы и принятие редакторского предложения создают только заявку в этом списке.</p>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      <p role="status">{notice}</p>
      <fieldset disabled={busy} className="space-y-5">
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1"><span className="block text-sm font-medium">Список правок</span><select className={selectClass} value={status} onChange={event => { setStatus(event.target.value); setError(''); }}>{Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <Button type="button" variant="outline" onClick={() => refresh().catch(err => setError(getErrorMessage(err, 'Не удалось обновить список.')))}>Обновить список</Button>
        </div>
        <details className="space-y-3 rounded-md border p-3">
          <summary className="cursor-pointer font-semibold">Добавить пропущенную правку</summary>
          <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1"><span className="block text-sm font-medium">Тип страницы</span><select className={selectClass} value={kind} onChange={event => { setKind(event.target.value); setSelected(null); setOptions([]); }}>{Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label><label className="space-y-1"><span className="text-sm font-medium">Название или адрес страницы</span><Input value={query} maxLength={80} onChange={event => { setQuery(event.target.value); setSelected(null); setOptions([]); }} /></label></div>
          <Button type="button" variant="outline" disabled={query.trim().length < 2} onClick={search}>Найти страницу</Button>
          {options.length > 0 && <ul className="space-y-1">{options.map(option => <li key={option.id}><Button type="button" variant="outline" onClick={() => { setSelected(option); setOptions([]); }}>{option.title} · {option.path}</Button></li>)}</ul>}
          {selected && <p className="text-sm">Выбрано: {selected.title} · {selected.path}</p>}
          <label className="block space-y-1"><span className="text-sm font-medium">Что изменилось</span><Input value={reason} maxLength={140} onChange={event => setReason(event.target.value)} /></label>
          <label className="block space-y-1"><span className="text-sm font-medium">Дата и время правки (Москва)</span><Input type="datetime-local" value={at} onChange={event => setAt(event.target.value)} /></label>
          <Button type="button" disabled={!selected || reason.trim().length < 3 || !at} onClick={add}>Добавить в предложения</Button>
        </details>
        {items.length === 0 && <p className="text-sm">В этом списке нет предложений.</p>}
        <ul className="space-y-4">{items.map(item => <li key={item.id} className="space-y-3 rounded-md border p-3">
          <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm"><span>{kinds[item.kind]}</span>{item.path ? <a className="font-medium underline" href={item.path} target="_blank" rel="noopener noreferrer">{item.title}</a> : <strong>{item.title}</strong>}<time dateTime={item.at}>{dates.format(new Date(item.at))}</time><span>{statuses[item.status]}</span></div>
          {item.changes?.length > 0 && <ul className="space-y-2 text-sm">{item.changes.map((change, index) => <li key={`${change.field}-${index}`} className="rounded bg-muted p-2">
            <strong>{change.label}</strong><div className="mt-1 grid gap-2 md:grid-cols-2"><p className="break-words"><span className="font-medium">Было: </span>{change.before || 'Не было'}</p><p className="break-words"><span className="font-medium">Стало: </span>{change.after || 'Удалено'}</p></div>
          </li>)}</ul>}
          <label className="block space-y-1"><span className="text-sm font-medium">Подпись для главной: {item.title}</span><Input maxLength={140} value={drafts[item.id] ?? item.reason} onChange={event => setDrafts(current => ({ ...current, [item.id]: event.target.value }))} /></label>
          {!item.current && <p className="text-sm text-muted-foreground">Страница изменилась или недоступна. Скрыть предложение можно. Для подтверждения нужна новая проверка и новое предложение.</p>}
          <div className="flex flex-wrap gap-2"><Button type="button" disabled={!item.current || (drafts[item.id] ?? item.reason).trim().length < 3} onClick={() => decide(item, 'approve')}>Подтвердить для главной</Button><Button type="button" variant="outline" onClick={() => decide(item, 'hide')}>Скрыть эту запись</Button></div>
        </li>)}</ul>

      </fieldset>
    </CardContent>
  </Card>;
}
