import { useEffect, useState } from 'react';
import { Check, Clock, ExternalLink, Loader2, Mail, PencilLine, Search, X } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { correctionSuggestionsApi } from '../utils/api';

const FILTERS = [
  ['new', 'Новые'],
  ['in_review', 'В работе'],
  ['fixed', 'Обработанные'],
  ['rejected', 'Отклонённые'],
  ['', 'Все'],
  ['retention', 'Проверка хранения'],
];

const PAGE_SIZE = 100;

const STATUS_LABELS = {
  new: 'Новое',
  in_review: 'В работе',
  fixed: 'Исправлено',
  rejected: 'Отклонено',
};

function SuggestionCard({ item, busy, onReview, onRetentionCheck }) {
  const [comment, setComment] = useState(item.admin_comment || '');
  const isContact = item.page_path === '/contacts' && Boolean(item.sender_name);
  const emailSubject = encodeURIComponent(isContact ? `Re: ${item.section}` : `Предложение исправления на Humorpedia: ${item.page_title}`);
  const emailAddress = item.email && encodeURIComponent(item.email).replace(/%40/g, '@');
  const pageHref = isContact ? null : getSameSitePath(item.page_path);
  const completedLabel = isContact ? 'Обработано' : STATUS_LABELS.fixed;
  const isOpen = item.status === 'new' || item.status === 'in_review';

  return (
    <Card>
      <CardContent className="space-y-4 p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold">{isContact ? item.section : item.page_title}</h2>
              <Badge variant={item.status === 'new' ? 'default' : 'secondary'}>
                {item.status === 'fixed' ? completedLabel : STATUS_LABELS[item.status] || item.status}
              </Badge>
              {item.retention_due && <Badge variant="outline">Пора проверить хранение</Badge>}
            </div>
            <p className="mt-1 text-sm text-muted-foreground">
              {isContact ? `Со страницы «Контакты» · ${item.sender_name}` : item.section} · {new Date(item.created_at).toLocaleString('ru-RU')}
            </p>
            <p className="mt-1 break-all text-xs text-muted-foreground">Номер обращения <code>{item._id}</code></p>
          </div>
          {pageHref && <Button variant="outline" size="sm" asChild>
            <a href={pageHref} target="_blank" rel="noopener noreferrer">
              <ExternalLink className="mr-2 h-4 w-4" />Открыть страницу
            </a>
          </Button>}
        </div>

        <div className="rounded-md bg-muted p-4 whitespace-pre-wrap text-sm">{item.message}</div>

        {item.source && (
          <div className="text-sm">
            <span className="font-medium">Источник: </span>
            {/^https?:\/\//i.test(item.source) ? (
              <a className="text-blue-600 hover:underline break-all" href={item.source} target="_blank" rel="noopener noreferrer">
                {item.source}
              </a>
            ) : item.source}
          </div>
        )}

        {isOpen ? (
          <div className="space-y-2">
            <label htmlFor={`comment-${item._id}`} className="text-sm font-medium">Комментарий редакции</label>
            <Textarea
              id={`comment-${item._id}`}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              maxLength={2000}
              rows={2}
              placeholder="Внутренняя заметка или текст ответа"
            />
          </div>
        ) : item.admin_comment ? (
          <div className="rounded-md border p-3 text-sm whitespace-pre-wrap">
            <span className="font-medium">Комментарий редакции: </span>{item.admin_comment}
          </div>
        ) : null}

        <div className="flex flex-wrap gap-2">
          {item.retention_due && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onRetentionCheck(item._id)}>
              <Clock className="mr-2 h-4 w-4" />Отметить проверку хранения
            </Button>
          )}
          {isOpen && item.status === 'new' && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onReview(item._id, 'in_review', comment)}>
              <Search className="mr-2 h-4 w-4" />Взять в работу
            </Button>
          )}
          {isOpen && (
            <Button size="sm" disabled={busy} onClick={() => onReview(item._id, 'fixed', comment)}>
              <Check className="mr-2 h-4 w-4" />{completedLabel}
            </Button>
          )}
          {isOpen && (
            <Button size="sm" variant="destructive" disabled={busy} onClick={() => onReview(item._id, 'rejected', comment)}>
              <X className="mr-2 h-4 w-4" />Отклонить
            </Button>
          )}
          {emailAddress && (
            <Button size="sm" variant="outline" asChild>
              <a href={`mailto:${emailAddress}?subject=${emailSubject}`}>
                <Mail className="mr-2 h-4 w-4" />Ответить: {item.email}
              </a>
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function getSameSitePath(path) {
  if (!path?.startsWith('/') || path.startsWith('//')) return null;
  try {
    return new URL(path, window.location.origin).origin === window.location.origin ? path : null;
  } catch {
    return null;
  }
}

export default function CorrectionSuggestionsPage() {
  const [filter, setFilter] = useState('new');
  const [page, setPage] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const isRetentionQueue = filter === 'retention';

  useEffect(() => {
    let current = true;
    const load = async () => {
      setLoading(true);
      setData(null);
      setError('');
      try {
        const params = isRetentionQueue
          ? { retention_due: true, limit: PAGE_SIZE, skip: page * PAGE_SIZE }
          : { status: filter || undefined, limit: PAGE_SIZE };
        const response = await correctionSuggestionsApi.list(params);
        if (!current) return;

        const lastPage = Math.max(0, Math.ceil(response.data.total / PAGE_SIZE) - 1);
        if (page > lastPage) setPage(lastPage);
        else setData(response.data);
      } catch {
        if (current) setError('Не удалось загрузить обращения');
      } finally {
        if (current) setLoading(false);
      }
    };
    load();
    return () => { current = false; };
  }, [filter, isRetentionQueue, page, refresh]);

  const save = async (request) => {
    setBusy(true);
    setError('');
    try {
      await request();
      setLoading(true);
      setRefresh((value) => value + 1);
    } catch {
      setError('Не удалось обновить обращение');
    } finally {
      setBusy(false);
    }
  };

  const review = (id, status, comment) => save(() => correctionSuggestionsApi.review(id, {
    status, admin_comment: comment || null,
  }));
  const markRetentionChecked = (id) => save(() => correctionSuggestionsApi.markRetentionChecked(id));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold">Обращения и правки</h1>
        <p className="mt-1 text-muted-foreground">Сообщения с формы «Контакты» и предложения исправлений на страницах сайта</p>
      </div>

      <div className="flex flex-wrap gap-2">
        {FILTERS.map(([value, label]) => (
          <Button
            key={label}
            variant={filter === value ? 'default' : 'outline'}
            aria-pressed={filter === value}
            size="sm"
            onClick={() => { setFilter(value); setPage(0); }}
          >
            {label}
          </Button>
        ))}
      </div>

      {isRetentionQueue && <p className="text-sm text-muted-foreground">
        Открытые обращения, полученные 90 дней назад или раньше. Отметка снимает обращение с проверки хранения.
      </p>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

      {loading ? (
        <div className="flex h-48 items-center justify-center"><Loader2 className="h-8 w-8 animate-spin" /></div>
      ) : !data ? null : data.items.length ? (
        <div className="space-y-4">
          {data.items.map((item) => (
            <SuggestionCard key={item._id} item={item} busy={busy} onReview={review} onRetentionCheck={markRetentionChecked} />
          ))}
          {isRetentionQueue && data.total > PAGE_SIZE && <nav aria-label="Страницы проверки хранения" className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Назад</Button>
            <span className="text-sm text-muted-foreground">Страница {page + 1} из {Math.ceil(data.total / PAGE_SIZE)}</span>
            <Button size="sm" variant="outline" disabled={(page + 1) * PAGE_SIZE >= data.total} onClick={() => setPage(page + 1)}>Далее</Button>
          </nav>}
        </div>
      ) : (
        <div className="rounded-lg border bg-white py-12 text-center text-muted-foreground">
          <PencilLine className="mx-auto mb-3 h-10 w-10 opacity-40" />
          {isRetentionQueue ? 'Обращений для проверки хранения нет' : 'Обращений с таким статусом нет'}
        </div>
      )}
    </div>
  );
}
