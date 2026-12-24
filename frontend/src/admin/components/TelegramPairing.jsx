import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { editorialImportsApi } from '../utils/api';

export default function TelegramPairing() {
  const [status, setStatus] = useState(null);
  const [invite, setInvite] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const { data } = await editorialImportsApi.telegramStatus();
        if (!active) return;
        setStatus(data);
        if (data.connected || !data.available) setInvite(null);
      } catch {
        if (active && invite) setError('Не удалось проверить подключение. Обновите страницу.');
      }
    };
    refresh();
    if (!invite) return () => { active = false; };
    const poll = setInterval(refresh, 5000);
    const expire = setTimeout(() => setInvite(null), Math.max(0, Date.parse(invite.until) - Date.now()));
    return () => { active = false; clearInterval(poll); clearTimeout(expire); };
  }, [invite]);

  const createLink = async () => {
    setBusy(true);
    setError('');
    try {
      const { data } = await editorialImportsApi.telegramPair();
      if (!/^https:\/\/t\.me\/[a-zA-Z0-9_]{5,32}\?start=join_[A-Za-z0-9_-]{43}$/.test(data.link)) throw new Error();
      setInvite(data);
    } catch {
      setError('Не удалось получить ссылку. Обновите страницу и проверьте подключение.');
    } finally {
      setBusy(false);
    }
  };

  if (!status?.available) return null;
  if (status.connected) return <p role="status" className="text-sm">Telegram подключён. Бот пришлёт все заметки, которые ещё ждут решения.</p>;
  return <section aria-label="Подключение Telegram" className="flex flex-wrap items-center gap-3 rounded-lg border bg-white p-4">
    <div className="min-w-0 flex-1 basis-64">
      <h2 className="font-semibold">Карточки в Telegram</h2>
      <p className="text-sm text-muted-foreground">{invite
        ? 'Откройте ссылку в своём Telegram и нажмите «Запустить». Ссылка действует 5 минут. Никому её не пересылайте.'
        : 'Получайте в личном чате новые заметки и все карточки, которые ещё ждут решения.'}</p>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </div>
    {invite
      ? <Button asChild><a href={invite.link} target="_blank" rel="noreferrer noopener">Открыть Telegram</a></Button>
      : <Button type="button" disabled={busy} onClick={createLink}>Подключить Telegram</Button>}
  </section>;
}
