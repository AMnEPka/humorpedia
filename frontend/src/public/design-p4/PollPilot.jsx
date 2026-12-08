import { useId, useLayoutEffect, useRef } from 'react';
import { Check, Loader2, LockKeyhole, RotateCcw } from 'lucide-react';
import './PollPilot.css';

const INTEGER_FORMAT = new Intl.NumberFormat('ru');
const PERCENT_FORMAT = new Intl.NumberFormat('ru', { maximumFractionDigits: 1 });
const PLURAL = new Intl.PluralRules('ru');
const VOTE_WORDS = { one: 'голос', few: 'голоса', many: 'голосов' };

const safeCount = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
const safePercent = value => Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : null;

function PollResults({ options, total, personalOptionId }) {
  const totalVotes = safeCount(total);
  return <>
    <ul className="hp-poll-list">
      {options.map(option => {
        const personal = option.id === personalOptionId;
        const percent = safePercent(option.percent);
        const votes = safeCount(option.votes);
        return <li key={option.id} className="hp-poll-result" data-selected={personal || undefined}>
          <div className="hp-poll-result-row">
            <div className="hp-poll-answer">
              <span>{option.text}</span>
              {personal && <small className="hp-poll-personal"><Check size={15} aria-hidden="true" /> Ваш выбор</small>}
            </div>
            <div className="hp-poll-metrics">
              {percent !== null && <strong>{PERCENT_FORMAT.format(percent)}%</strong>}
              {votes !== null && <span>{INTEGER_FORMAT.format(votes)} {VOTE_WORDS[PLURAL.select(votes)]}</span>}
            </div>
          </div>
          {percent !== null && <div className="hp-poll-track" aria-hidden="true">
            <div className="hp-poll-fill" style={{ width: `${percent}%` }} />
          </div>}
        </li>;
      })}
    </ul>
    {totalVotes !== null && <p className="hp-poll-total">Всего голосов: {INTEGER_FORMAT.format(totalVotes)}</p>}
  </>;
}

export default function PollPilot({ pollId, poll, selected, onSelect, onVote, onCancel, onRetry, loading, pending, cancelled, error }) {
  const questionId = useId();
  const hintId = useId();
  const status = useRef(null);
  const firstOption = useRef(null);
  const cancelButton = useRef(null);
  const submittedFocus = useRef(null);
  const options = Array.isArray(poll?.options)
    ? poll.options.filter(option => typeof option?.id === 'string' && option.id && typeof option.text === 'string') : [];
  const archived = poll?.archive_mode === true;
  const closed = archived || poll?.voting_closed === true;
  const personalOptionId = archived ? null : options.find(option => option.id === poll?.selected_option_id)?.id;
  const canVote = Boolean(poll && !closed && !poll.selected_option_id && poll.can_vote !== false && options.length > 0);
  const showResults = (closed || Boolean(personalOptionId)) && poll?.results_visible === true;
  const hasQuestion = typeof poll?.question === 'string' && Boolean(poll.question);

  useLayoutEffect(() => {
    if (pending || !submittedFocus.current) return;
    const { action, control } = submittedFocus.current;
    submittedFocus.current = null;
    const focusTarget = action === 'cancel'
      ? (cancelled ? firstOption.current : error && cancelButton.current)
      : (personalOptionId && status.current);
    if (!focusTarget) return;
    const { activeElement, body } = focusTarget.ownerDocument;
    if (activeElement === control || activeElement === body) focusTarget.focus({ preventScroll: true });
  }, [cancelled, error, personalOptionId, pending]);

  function rememberFocus(action, element) {
    const { activeElement } = element.ownerDocument;
    submittedFocus.current = element.contains(activeElement) ? { action, control: activeElement } : null;
  }

  function submit(event) {
    event.preventDefault();
    rememberFocus('vote', event.currentTarget);
    onVote();
  }

  function cancel(event) {
    rememberFocus('cancel', event.currentTarget);
    onCancel();
  }

  return <section className="hp-poll" data-poll-id={pollId} aria-busy={loading || Boolean(pending)}
    aria-labelledby={hasQuestion ? questionId : undefined} aria-label={hasQuestion ? undefined : 'Опрос'}>
    {loading && <p className="hp-poll-status" role="status"><Loader2 size={17} className="animate-spin" aria-hidden="true" /> Загрузка опроса…</p>}
    {hasQuestion && <h2 id={questionId} className="hp-poll-question">{poll.question}</h2>}
    {closed && <div className="hp-poll-state">
      <p className="hp-poll-status"><LockKeyhole size={15} aria-hidden="true" /><strong>Опрос закрыт</strong></p>
      <p>Голосование завершено</p>
    </div>}
    {!closed && poll && <div className="hp-poll-state-row">
      <p className="hp-poll-status" role="status" ref={status} tabIndex={-1}>
        {pending === 'cancel' && 'Отменяем голос…'}
        {personalOptionId && pending !== 'cancel' && <><Check size={17} aria-hidden="true" /> Голос учтён</>}
        {cancelled && 'Голос отменён'}
        {!personalOptionId && !canVote && !cancelled && 'Голосование недоступно'}
      </p>
      {personalOptionId && <button type="button" className="hp-poll-cancel" title="Отменить голос" aria-label="Отменить голос"
        disabled={Boolean(pending)} onClick={cancel} ref={cancelButton}>
        {pending === 'cancel' ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> :
          <RotateCcw size={18} aria-hidden="true" />}
      </button>}
    </div>}
    {canVote && <form onSubmit={submit}>
      <p className="hp-poll-hint" id={hintId}>Один вариант ответа</p>
      <fieldset className="hp-poll-list" aria-labelledby={hasQuestion ? questionId : undefined} aria-describedby={hintId} disabled={Boolean(pending)}>
        {options.map((option, index) => <label key={option.id} className="hp-poll-choice" data-selected={selected === option.id || undefined}>
          <input type="radio" name={questionId} value={option.id} checked={selected === option.id}
            ref={index === 0 ? firstOption : undefined} onChange={() => onSelect(option.id)} />
          <span>{option.text}</span>
        </label>)}
      </fieldset>
      <button type="submit" className="hp-poll-submit" disabled={!selected || Boolean(pending)}>
        {pending === 'vote' && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
        {pending === 'vote' ? 'Отправляем…' : 'Проголосовать'}
      </button>
    </form>}
    {showResults && <PollResults options={options} total={poll.total_votes} personalOptionId={personalOptionId} />}
    {error && <p className="hp-poll-error" role="alert">{error}</p>}
    {error && !poll && <button type="button" className="hp-poll-submit" onClick={onRetry}>Повторить</button>}
  </section>;
}
