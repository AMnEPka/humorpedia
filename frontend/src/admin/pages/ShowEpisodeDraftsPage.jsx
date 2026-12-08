import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../utils/api';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';

const archives = [
  { id: 'gromkiy-vopros', title: 'Громкий вопрос' },
  { id: 'kontakty', title: 'Контакты' },
];

function errorText(error, fallback) {
  if (error?.response?.status === 409) return 'Изменения уже сохранены другим редактором. Обновите список и проверьте актуальную версию.';
  const detail = error?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
}

function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Не удалось прочитать файл'));
    reader.readAsText(file);
  });
}

function formatTimecode(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) return null;
  const value = Math.max(0, Math.floor(Number(seconds)));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const remainder = value % 60;
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${String(remainder).padStart(2, '0')}` : `${String(minutes).padStart(2, '0')}:${String(remainder).padStart(2, '0')}`;
}

function removeReconstructionReview(draft, questionId) {
  if (!questionId || !draft.reconstruction_reviews?.[questionId]) return draft;
  const reconstructionReviews = { ...draft.reconstruction_reviews };
  delete reconstructionReviews[questionId];
  return { ...draft, reconstruction_reviews: reconstructionReviews };
}

export default function ShowEpisodeDraftsPage() {
  const [archiveKey, setArchiveKey] = useState('');
  const [items, setItems] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const selectedIdRef = useRef('');
  const loadRequestRef = useRef(0);
  const [editing, setEditing] = useState(null);
  const [importText, setImportText] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [confirmPublish, setConfirmPublish] = useState(false);

  const load = useCallback(async () => {
    const requestId = ++loadRequestRef.current;
    setLoading(true);
    setError('');
    try {
      const received = [];
      let skip = 0;
      let total = 0;
      do {
        const params = { archive_key: archiveKey || undefined, limit: 100, ...(skip ? { skip } : {}) };
        const { data } = await api.get('/show-episodes/drafts', { params });
        if (requestId !== loadRequestRef.current) return;
        const page = data.items || [];
        if (!skip) total = data.total ?? page.length;
        received.push(...page);
        skip += page.length;
        if (!page.length) break;
      } while (skip < total);
      const nextItems = [...new Map(received.map(item => [item.id || item._id, item])).values()];
      setItems(nextItems);
      const currentSelection = selectedIdRef.current;
      const nextSelected = nextItems.some(item => (item.id || item._id) === currentSelection) ? currentSelection : (nextItems[0]?.id || nextItems[0]?._id || '');
      selectedIdRef.current = nextSelected;
      setSelectedId(nextSelected);
      setEditing(nextItems.find(item => (item.id || item._id) === nextSelected) || null);
      setDirty(false);
    } catch (err) {
      if (requestId !== loadRequestRef.current) return;
      setError(errorText(err, 'Не удалось загрузить черновики выпусков'));
      setItems([]);
      selectedIdRef.current = '';
      setSelectedId('');
      setEditing(null);
    } finally {
      if (requestId === loadRequestRef.current) setLoading(false);
    }
  }, [archiveKey]);

  useEffect(() => {
    load();
    return () => { loadRequestRef.current += 1; };
  }, [load]);

  const dirtyMessage = 'Сначала сохраните изменения.';
  const blockForDirty = () => {
    if (!dirty) return false;
    setNotice(dirtyMessage);
    return true;
  };

  const changeArchive = (nextArchiveKey) => {
    if (busy || nextArchiveKey === archiveKey) return;
    if (blockForDirty()) return;
    selectedIdRef.current = '';
    setArchiveKey(nextArchiveKey);
    setSelectedId('');
    setEditing(null);
  };

  const selectDraft = (draft) => {
    const id = draft.id || draft._id;
    if (busy || id === selectedIdRef.current) return;
    if (blockForDirty()) return;
    selectedIdRef.current = id;
    setSelectedId(id);
    setEditing(draft);
    setDirty(false);
    setConfirmPublish(false);
    setError('');
    setNotice('');
  };

  const updateDraft = (field, value) => {
    setDirty(true);
    setEditing(current => ({ ...current, [field]: value }));
  };
  const updateQuestion = (index, field, value) => {
    setDirty(true);
    setEditing(current => {
      const questionId = current.questions[index]?.id;
      const updated = removeReconstructionReview(current, questionId);
      return {
        ...updated,
        questions: updated.questions.map((question, questionIndex) => questionIndex === index ? { ...question, [field]: value } : question),
      };
    });
  };
  const updateReconstruction = (index, field, value) => {
    setDirty(true);
    setEditing(current => {
      const questionId = current.questions[index]?.id;
      const updated = removeReconstructionReview(current, questionId);
      return {
        ...updated,
        questions: updated.questions.map((question, questionIndex) => questionIndex === index
          ? { ...question, reconstruction: { ...question.reconstruction, [field]: value } }
          : question),
      };
    });
  };

  const importDrafts = async () => {
    if (busy || blockForDirty()) return;
    setError('');
    setNotice('');
    let payload;
    try { payload = JSON.parse(importText); }
    catch { setError('Проверьте JSON: не удалось его разобрать.'); return; }
    if (!payload || !['gromkiy-vopros', 'kontakty'].includes(payload.archive_key) || !Array.isArray(payload.episodes)) {
      setError('В JSON нужны archive_key и массив episodes.');
      return;
    }
    if (!payload.episodes.length) {
      setError('Добавьте хотя бы один выпуск в массив episodes.');
      return;
    }
    setBusy(true);
    try {
      const { data } = await api.post('/show-episodes/drafts/import', payload);
      setNotice(`Импорт завершён: новых черновиков ${data.created ?? 0}, без изменений ${data.unchanged ?? 0}.`);
      await load();
    } catch (err) { setError(errorText(err, 'Не удалось импортировать черновики')); }
    finally { setBusy(false); }
  };

  const saveDraft = async () => {
    if (!editing || busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const id = editing.id || editing._id;
      const { data } = await api.put(`/show-episodes/drafts/${id}`, {
        revision: editing.revision,
        guest: editing.guest,
        episode_number: editing.episode_number === '' || editing.episode_number == null ? null : editing.episode_number,
        questions: editing.questions.map(question => question.reconstruction && question.text === ''
          ? { ...question, text: null }
          : question),
      });
      setEditing(data);
      setItems(current => current.map(item => (item.id || item._id) === id ? data : item));
      setDirty(false);
      setNotice('Черновик сохранён.');
    } catch (err) { setError(errorText(err, 'Не удалось сохранить черновик')); }
    finally { setBusy(false); }
  };

  const confirmReconstruction = async question => {
    if (!editing || busy) return;
    if (dirty) {
      setNotice(dirtyMessage);
      return;
    }
    const id = editing.id || editing._id;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const { data } = await api.post(
        `/show-episodes/drafts/${id}/reconstructions/${encodeURIComponent(question.id)}/confirm`,
        { revision: editing.revision },
      );
      if (selectedIdRef.current !== id) return;
      setEditing(data);
      setItems(current => current.map(item => (item.id || item._id) === id ? data : item));
      setDirty(false);
      setNotice(`Реконструкция вопроса подтверждена. Revision ${data.revision}.`);
    } catch (err) { setError(errorText(err, 'Не удалось подтвердить реконструкцию')); }
    finally { setBusy(false); }
  };

  const publishDraft = async () => {
    if (!editing || busy || dirty) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const id = editing.id || editing._id;
      const { data } = await api.post(`/show-episodes/drafts/${id}/publish`, { revision: editing.revision });
      setItems(current => current.filter(item => (item.id || item._id) !== id));
      selectedIdRef.current = '';
      setEditing(null);
      setSelectedId('');
      setConfirmPublish(false);
      setNotice(`Выпуск ${data.episode_number} опубликован.`);
    } catch (err) { setError(errorText(err, 'Не удалось опубликовать выпуск')); }
    finally { setBusy(false); }
  };

  return (
    <div className="space-y-5">
      <h1 className="text-3xl font-bold">Черновики выпусков</h1>
      <p>Проверьте вопросы и ответы выпуска. Публикация открывает весь выпуск целиком.</p>

      <Card><CardContent className="space-y-3 p-4">
        <h2 className="text-lg font-semibold">Импорт готовых черновиков</h2>
        <label className="block space-y-1"><span className="text-sm font-medium">Загрузить JSON-файл</span><Input type="file" accept="application/json,.json" disabled={busy} onChange={async event => {
          const file = event.target.files?.[0];
          if (!file) return;
          try { setImportText(await readFile(file)); setError(''); } catch (err) { setError(err.message); }
        }} /></label>
        <label className="block space-y-1"><span className="text-sm font-medium">JSON для импорта</span><Textarea aria-label="JSON для импорта" rows={6} disabled={busy} value={importText} onChange={event => setImportText(event.target.value)} placeholder={'{"archive_key":"kontakty","episodes":[]}'}/></label>
        <Button type="button" disabled={busy || !importText.trim()} onClick={importDrafts}>{busy ? 'Обработка…' : 'Импортировать черновики'}</Button>
      </CardContent></Card>

      <div className="flex flex-wrap items-end gap-3">
        <label className="space-y-1"><span className="block text-sm font-medium">Архив</span><select aria-label="Архив" className="h-9 rounded-md border bg-background px-3" disabled={busy} value={archiveKey} onChange={event => changeArchive(event.target.value)}><option value="">Все архивы</option>{archives.map(archive => <option key={archive.id} value={archive.id}>{archive.title}</option>)}</select></label>
        <Button type="button" variant="outline" disabled={loading || busy} onClick={() => { if (!blockForDirty()) load(); }}>Обновить список</Button>
      </div>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {notice && <p role="status" className="text-green-800">{notice}</p>}
      {loading ? <p role="status">Загружаем черновики…</p> : <div className="grid gap-4 lg:grid-cols-[minmax(15rem,0.8fr)_minmax(0,1.2fr)]">
        <div className="space-y-2" aria-label="Список черновиков">
          {items.map(draft => <Button key={draft.id || draft._id} type="button" disabled={busy} variant={(draft.id || draft._id) === selectedId ? 'default' : 'outline'} aria-pressed={(draft.id || draft._id) === selectedId} className="h-auto w-full justify-start whitespace-normal py-3 text-left" onClick={() => selectDraft(draft)}>
            <span>{draft.archive_key === 'kontakty' ? 'Контакты' : 'Громкий вопрос'} · выпуск {draft.episode_number ?? 'без номера'}</span>{draft.guest && <span className="ml-1">· {draft.guest}</span>}
          </Button>)}
          {!items.length && <p className="rounded-md border p-3">Черновиков нет.</p>}
        </div>
        {editing && <Card><CardContent className="space-y-4 p-4 sm:p-6">
          <div><h2 className="text-xl font-semibold">Выпуск {editing.episode_number ?? 'без номера'}</h2><p>{editing.archive_key === 'kontakty' ? 'Контакты' : 'Громкий вопрос'} · revision {editing.revision}</p>
            {editing.source_url && <a className="break-all text-blue-700 underline" href={editing.source_url} target="_blank" rel="noreferrer">Источник выпуска</a>}
            {!!editing.warnings?.length && <ul className="mt-2 list-inside list-disc text-amber-800">{editing.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1"><span>Номер выпуска</span><Input type="number" disabled={busy} value={editing.episode_number ?? ''} onChange={event => updateDraft('episode_number', event.target.value === '' ? '' : Number(event.target.value))} /></label>
            <label className="space-y-1"><span>Гость</span><Input disabled={busy} value={editing.guest || ''} onChange={event => updateDraft('guest', event.target.value)} /></label>
          </div>
          <ol className="space-y-3">{(editing.questions || []).map((question, index) => <li key={question.id || index} className="space-y-2 rounded-md border p-3">
            <div className="text-sm font-medium">{question.round === 'extra' ? 'Дополнительный раунд' : 'Основной раунд'} · вопрос {index + 1}</div>
            <label className="block space-y-1"><span>{question.reconstruction ? 'Исходный текст вопроса' : 'Текст вопроса'} {index + 1}</span><Textarea disabled={busy} aria-label={`${question.reconstruction ? 'Исходный текст вопроса' : 'Текст вопроса'} ${index + 1}`} value={question.text || ''} onChange={event => updateQuestion(index, 'text', event.target.value)} /></label>
            {question.reconstruction && <div className="space-y-2 rounded-md border border-amber-400 bg-amber-50 p-3">
              <p className="font-semibold text-amber-900">Реконструкция: {editing.reconstruction_reviews?.[question.id] ? 'подтверждена' : 'требуется подтверждение'}</p>
              <label className="block space-y-1"><span>Реконструированный текст вопроса {index + 1}</span><Textarea disabled={busy} aria-label={`Реконструированный текст вопроса ${index + 1}`} value={question.reconstruction.text || ''} onChange={event => updateReconstruction(index, 'text', event.target.value)} /></label>
              <label className="block space-y-1"><span>Основание реконструкции вопроса {index + 1}</span><Textarea disabled={busy} aria-label={`Основание реконструкции вопроса ${index + 1}`} value={question.reconstruction.reason || ''} onChange={event => updateReconstruction(index, 'reason', event.target.value)} /></label>
              {editing.reconstruction_reviews?.[question.id]
                ? <p className="text-sm text-green-800">Подтверждено редактором {editing.reconstruction_reviews[question.id].confirmed_by || '—'} · {editing.reconstruction_reviews[question.id].confirmed_at || ''}</p>
                : <Button type="button" variant="outline" disabled={busy || dirty} onClick={() => confirmReconstruction(question)}>Подтвердить реконструкцию вопроса {index + 1}</Button>}
              {dirty && <p className="text-sm text-amber-800">Сначала сохраните изменения, чтобы подтвердить реконструкцию.</p>}
            </div>}
            <label className="block space-y-1"><span>Ответ на вопрос {index + 1}</span><Textarea disabled={busy} aria-label={`Ответ на вопрос ${index + 1}`} value={question.answer ?? ''} placeholder="Ответ пока не подтверждён" onChange={event => updateQuestion(index, 'answer', event.target.value || null)} /></label>
            {question.evidence && <p className="text-sm text-muted-foreground"><span className="font-medium">Основание:</span> {question.evidence}</p>}
            {(question.start_seconds != null || question.end_seconds != null) && <p className="text-sm">
              {editing.source_url ? <a className="text-blue-700 underline" href={editing.source_url} target="_blank" rel="noreferrer">Источник · {formatTimecode(question.start_seconds) || 'начало'}–{formatTimecode(question.end_seconds) || 'конец'}</a> : <>Таймкод: {formatTimecode(question.start_seconds) || 'начало'}–{formatTimecode(question.end_seconds) || 'конец'}</>}
            </p>}
          </li>)}</ol>
          <div className="flex flex-wrap gap-2"><Button type="button" disabled={busy} onClick={saveDraft}>Сохранить черновик</Button><Button type="button" variant="outline" disabled={busy || dirty} onClick={() => setConfirmPublish(true)}>Опубликовать выпуск</Button></div>
          {dirty && <p className="text-sm text-amber-800">Сначала сохраните изменения, чтобы опубликовать актуальную версию.</p>}
          {confirmPublish && <div className="space-y-2 rounded-md border border-amber-500 bg-amber-50 p-3" role="alertdialog" aria-label="Подтверждение публикации">
            <p>Публикация сделает весь выпуск доступным публично.</p>
            <div className="flex gap-2"><Button type="button" disabled={busy} onClick={publishDraft}>Подтвердить публикацию</Button><Button type="button" variant="outline" disabled={busy} onClick={() => setConfirmPublish(false)}>Отмена</Button></div>
          </div>}
        </CardContent></Card>}
      </div>}
    </div>
  );
}
