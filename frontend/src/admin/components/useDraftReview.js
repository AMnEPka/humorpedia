import { useEffect, useRef, useState } from 'react';
import { editorialImportsApi, getErrorMessage } from '../utils/api';

export function useDraftReview(item, revision, onUpdate, setError) {
  const managed = item.kind === 'news' && item.telegram_draft === true && ['pending', 'conflict', 'publishing'].includes(item.status);
  const [blocked, setBlocked] = useState(false);
  const [pending, setPending] = useState(false);
  const claim = item.review_claim;
  const until = claim?.until;
  const mine = managed && !blocked && item.review_mine && !!claim;
  const identity = mine ? { review_claim_id: claim.id } : {};
  const lastActivity = useRef(0);

  useEffect(() => {
    setBlocked(false);
    if (!until) return undefined;
    const timer = setTimeout(() => {
      setBlocked(true);
      onUpdate();
    }, Math.max(0, Date.parse(until) - Date.now()) + 100);
    return () => clearTimeout(timer);
  }, [claim?.id, until, item.revision, onUpdate]);

  useEffect(() => { lastActivity.current = 0; }, [claim?.id]);

  const action = async (op) => {
    if (pending) return;
    setPending(true);
    if (op !== 'touch') setError('');
    try {
      const { data } = await editorialImportsApi[op](item._id, { revision, ...identity });
      onUpdate(data, op);
      return true;
    } catch (err) {
      if (err.response?.status === 409) {
        setBlocked(true);
        onUpdate();
      }
      setError(getErrorMessage(err, 'Не удалось обновить состояние карточки. Проверьте соединение.'));
    } finally {
      setPending(false);
    }
  };

  // Only input from this editor renews the reservation. Passive polling never does.
  const activity = () => {
    if (mine && !pending && Date.now() - lastActivity.current > 30000) {
      lastActivity.current = Date.now();
      action('touch');
    }
  };

  return { managed, mine, identity, pending, action, activity };
}
