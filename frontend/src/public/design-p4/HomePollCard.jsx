import { useId, useLayoutEffect, useRef, useState } from 'react';
import { Loader2, RotateCcw } from 'lucide-react';
import publicApi from '../utils/api';

const percentFormat = new Intl.NumberFormat('ru', { maximumFractionDigits: 1 });
const cancelLabel = 'Отменить голос';

export function isActiveHomePoll(poll) {
  return Boolean(poll && poll.status === 'published' && !poll.archive_mode && !poll.voting_closed &&
    typeof poll.id === 'string' && poll.id && typeof poll.question === 'string' && poll.question.trim() &&
    Array.isArray(poll.options) && poll.options.length >= 2 && poll.options.length <= 5 &&
    poll.options.every(option => typeof option?.id === 'string' && option.id && typeof option.text === 'string'));
}

export default function HomePollCard({ poll, onChange, label = 'Опрос' }) {
  const titleId = useId();
  const choices = useRef(null);
  const undo = useRef(null);
  const request = useRef(null);
  const previousFocus = useRef(null);
  const [pending, setPending] = useState(null);
  const [feedback, setFeedback] = useState({ text: '', error: false });
  const personal = poll.options.find(option => option.id === poll.selected_option_id)?.id;
  const canVote = !personal && poll.can_vote === true;
  const showResults = Boolean(personal && poll.results_visible);

  useLayoutEffect(() => () => { request.current = null; }, []);

  useLayoutEffect(() => {
    if (pending || !previousFocus.current) return;
    const { optionId, control } = previousFocus.current;
    previousFocus.current = null;
    const { activeElement, body } = control.ownerDocument;
    if (activeElement !== control && activeElement !== body) return;
    const buttons = Array.from(choices.current.querySelectorAll('button'));
    const target = personal ? undo.current : buttons.find(button => button.value === optionId) || buttons[0];
    target?.focus({ preventScroll: true });
  }, [pending, personal]);

  async function changeVote(optionId, control) {
    const cancelling = optionId === null;
    if (request.current || (cancelling ? !personal : !canVote)) return;
    const token = Symbol();
    request.current = token;
    previousFocus.current = control.ownerDocument.activeElement === control ? { optionId: optionId ?? personal, control } : null;
    setPending({ cancelling, optionId });
    setFeedback({ text: '', error: false });

    const confirmed = data => cancelling ? !data.selected_option_id && data.can_vote === true :
      data.options.some(option => option.id === data.selected_option_id) && data.results_visible === true;
    const announceSuccess = () => setFeedback({ text: cancelling ? 'Голос отменён' : 'Голос учтён', error: false });
    try {
      const { data } = cancelling ? await publicApi.cancelHomePollVote(poll.id) : await publicApi.voteHomePoll(poll.id, optionId);
      if (request.current !== token) return;
      if (!isActiveHomePoll(data) || data.id !== poll.id || !confirmed(data)) throw new Error('Vote state not confirmed');
      onChange(data);
      announceSuccess();
    } catch (error) {
      if (request.current !== token) return;
      const status = error.response?.status;
      if ([401, 404, 409, 422].includes(status)) {
        // Refresh the session and recover an already accepted vote without replaying the mutation.
        const current = await publicApi.getHomePoll().then(({ data }) => data, () => undefined);
        if (request.current !== token) return;
        if (current !== undefined) {
          const freshPoll = isActiveHomePoll(current) ? current : null;
          onChange(freshPoll);
          if (freshPoll?.id !== poll.id) return;
          if (!cancelling && status === 409 && confirmed(freshPoll)) {
            announceSuccess();
            return;
          }
        }
      }
      setFeedback({ text: cancelling ? 'Отмена не удалась.' : 'Голос не учтён.', error: true });
    } finally {
      if (request.current === token) {
        request.current = null;
        setPending(null);
      }
    }
  }

  return <article className="hp-p4-home-card hp-home-poll" data-poll-id={poll.id} aria-labelledby={titleId} aria-busy={Boolean(pending)}>
    <div>
      <div className="hp-home-poll-heading">
        <small>{label}</small>
        <h3 id={titleId}>{poll.question}</h3>
        {personal && <button className="hp-home-poll-undo" ref={undo} type="button" aria-label={cancelLabel} title={cancelLabel}
          aria-disabled={Boolean(pending)} onClick={event => changeVote(null, event.currentTarget)}>
          {pending?.cancelling ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> :
            <RotateCcw size={18} aria-hidden="true" />}
        </button>}
      </div>
      <ul className="hp-home-poll-options" aria-label={showResults ? 'Результаты опроса' : 'Выберите ответ'} ref={choices}>
        {poll.options.map(option => {
          const percent = Number.isFinite(option.percent) ? Math.min(100, Math.max(0, option.percent)) : null;
          const chosen = option.id === personal;
          const sending = pending?.optionId === option.id;
          return <li key={option.id} className="hp-home-poll-row">
            <span className="hp-home-poll-size" aria-hidden="true">{option.text}</span>
            {showResults ? <div className="hp-home-poll-result" data-selected={chosen || undefined}>
              <span>{option.text}{chosen && <span className="sr-only"> · ваш ответ</span>}</span>
              {percent !== null && <span className="hp-home-poll-percent">{percentFormat.format(percent)}%</span>}
              <span className="hp-home-poll-track" aria-hidden="true">
                {percent !== null && <span className="hp-home-poll-fill" style={{ width: `${percent}%` }} />}
              </span>
            </div> : <button className="hp-home-poll-choice" type="button" value={option.id}
              aria-disabled={!canVote || Boolean(pending)} data-sending={sending || undefined}
              onClick={event => changeVote(option.id, event.currentTarget)}>
              {sending ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> :
                <span className="hp-home-poll-circle" aria-hidden="true" />}
              <span>{option.text}</span>
            </button>}
          </li>;
        })}
      </ul>
      <p className="sr-only" role="status">
        {pending ? (pending.cancelling ? 'Отменяем голос…' : 'Отправляем голос…') : feedback.error ? '' : feedback.text}
      </p>
      <p className="hp-home-poll-feedback" role="alert">
        {feedback.error ? feedback.text : !canVote && !personal ? 'Недоступно.' : ''}
      </p>
    </div>
  </article>;
}
