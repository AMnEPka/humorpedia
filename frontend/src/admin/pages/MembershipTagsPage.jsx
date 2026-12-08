import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { contentApi, getErrorMessage } from '../utils/api';

const PAGE_SIZE = 25;
const reasons = {
  ambiguous_name: 'Это имя встречается в нескольких записях состава.',
  invalid_name: 'Название тега нужно проверить вручную.',
  person_candidate: 'Есть возможное совпадение с карточкой человека.',
  tag_collision: 'Такое название уже используется другим тегом.',
};

function TagReviewCard({ row, saving, onDecide }) {
  const { membership, team, related = [] } = row;
  const assignedTag = row.tag_name || row.tag;
  const [tag, setTag] = useState(assignedTag || membership.person_name || '');
  const years = [membership.from_year, membership.to_year].filter(Boolean).join('–');
  const entryId = membership._id || membership.id;
  const teamId = team?._id || team?.id || membership.team_id;
  const peers = related.filter(item => item.membership_id !== entryId);

  return (
    <article className="space-y-3 rounded-lg border bg-card p-4">
      <div>
        <h2 className="font-semibold">{membership.person_name}</h2>
        <Link className="text-blue-700 underline" to={`/admin/teams/${teamId}`}>
          {team?.name || team?.title || team?.slug || 'Открыть команду'}
        </Link>
        {years && <span className="ml-2 text-sm">{years}</span>}
        {membership.roles?.length > 0 && <span className="ml-2 text-sm">{membership.roles.join(', ')}</span>}
      </div>
      {row.reason && <p className="text-sm">{reasons[row.reason] || 'Требуется решение редактора.'}</p>}
      {row.matching_people?.length > 0 && (
        <ul aria-label="Возможные карточки людей" className="list-disc space-y-1 pl-5 text-sm">
          {row.matching_people.map(person => <li key={person.id}>
            <Link className="text-blue-700 underline" to={`/admin/people/${person.id}`}>{person.title}</Link>
            {person.primary_tag && <span> · тег «{person.primary_tag}»</span>}
          </li>)}
        </ul>
      )}
      {row.occupied_tags?.length > 0 && <p className="text-sm">Занятые названия тегов — {row.occupied_tags.join(', ')}</p>}
      {assignedTag && <p className="text-sm">Тег на странице команды — <strong>{assignedTag}</strong></p>}
      {row.tag_source === 'disabled' && <p className="text-sm">Для этой записи тег отключён.</p>}
      {peers.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer">Совпадающие записи ({peers.length})</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {peers.map(peer => (
              <li key={peer.membership_id}>
                <Link className="text-blue-700 underline" to={`/admin/teams/${peer.team_id}`}>{peer.team_name || peer.person_name}</Link>
                {peer.tag_name && <span> · тег «{peer.tag_name}»</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
        event.preventDefault();
        if (tag.trim()) onDecide(row, { action: 'assign', tag: tag.trim() });
      }}>
        <label className="min-w-0 flex-auto text-sm sm:max-w-md">
          Название тега
          <Input className="mt-1" value={tag} onChange={event => setTag(event.target.value)} required />
        </label>
        <Button type="submit" disabled={saving || !tag.trim()}>Сохранить тег</Button>
        {row.tag_source === 'manual' || row.tag_source === 'disabled' ? (
          <Button type="button" variant="outline" disabled={saving} onClick={() => onDecide(row, { action: 'reset' })}>
            Вернуть автоматический выбор
          </Button>
        ) : (
          <Button type="button" variant="outline" disabled={saving} onClick={() => onDecide(row, { action: 'disable' })}>
            Оставить без тега
          </Button>
        )}
      </form>
    </article>
  );
}

export default function MembershipTagsPage() {
  const [input, setInput] = useState('');
  const [filter, setFilter] = useState({ q: '', status: 'pending', skip: 0 });
  const [generation, setGeneration] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    contentApi.listMembershipTagReviews({ ...filter, limit: PAGE_SIZE })
      .then(({ data: result }) => {
        if (!active) return;
        if (filter.skip > 0 && filter.skip >= result.total) {
          setFilter(previous => ({ ...previous, skip: Math.max(0, Math.ceil(result.total / PAGE_SIZE) - 1) * PAGE_SIZE }));
          return;
        }
        setData(result);
      })
      .catch(err => {
        if (active) {
          setData(null);
          setError(getErrorMessage(err, 'Не удалось загрузить теги участников'));
        }
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filter, generation]);

  function changeFilter(changes) {
    setError('');
    setNotice('');
    setFilter(previous => ({ ...previous, skip: 0, ...changes }));
  }

  async function decide(row, decision) {
    setSaving(true);
    setNotice('');
    setError('');
    try {
      await contentApi.reviewMembershipTag(row.membership._id || row.membership.id, { ...decision, review_token: row.review_token });
      setNotice('Решение сохранено.');
      setGeneration(value => value + 1);
    } catch (err) {
      setError(getErrorMessage(err, 'Не удалось сохранить решение'));
      if (err.response?.status === 409) setGeneration(value => value + 1);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <Link className="text-blue-700 underline" to="/admin/teams">← Команды</Link>
      <header>
        <h1 className="text-3xl font-bold">Теги участников</h1>
        <p className="mt-2 max-w-3xl text-muted-foreground">Если в нескольких составах указан один человек, сохраните для этих записей одинаковый тег. Для полных тёзок укажите разные теги, например добавьте название команды в скобках.</p>
      </header>
      <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); changeFilter({ q: input.trim() }); }}>
        <label className="min-w-0 flex-auto text-sm sm:max-w-md">Имя или команда
          <Input value={input} onChange={event => setInput(event.target.value)} />
        </label>
        <Button type="submit" variant="outline">Найти</Button>
        <label className="text-sm">Показать
          <select className="block h-10 rounded-md border bg-background px-2" value={filter.status} onChange={event => changeFilter({ status: event.target.value })}>
            <option value="pending">Требуют решения</option>
            <option value="resolved">С решением</option>
            <option value="all">Все записи</option>
          </select>
        </label>
      </form>
      {notice && <p role="status" className="text-green-800">{notice}</p>}
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {loading ? <p role="status">Загрузка…</p> : data && (
        <>
          {data.total === 0 ? <p>По выбранным условиям записей нет.</p> : (
            <p className="text-sm text-muted-foreground">Записи {filter.skip + 1}–{filter.skip + data.items.length} из {data.total}</p>
          )}
          {data.items.map(row => (
            <TagReviewCard key={`${row.membership._id || row.membership.id}:${row.review_token}`} row={row} saving={saving} onDecide={decide} />
          ))}
          {data.total > PAGE_SIZE && <div className="flex gap-2">
            <Button variant="outline" disabled={saving || filter.skip === 0} onClick={() => changeFilter({ skip: filter.skip - PAGE_SIZE })}>Назад</Button>
            <Button variant="outline" disabled={saving || filter.skip + PAGE_SIZE >= data.total} onClick={() => changeFilter({ skip: filter.skip + PAGE_SIZE })}>Далее</Button>
          </div>}
        </>
      )}
    </div>
  );
}
