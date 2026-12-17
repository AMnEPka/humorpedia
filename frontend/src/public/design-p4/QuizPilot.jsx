import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigationType } from 'react-router-dom';
import { isPlaceholderMedia, mediaUrl } from '@/utils/media';
import { sanitizeHTML } from '../utils/sanitize';
import { sharePage } from '../utils/share';
import { publicApi } from '../utils/api';
import { TeamTags } from './TeamProfile';
import { isQuizAnswerCorrect, quizResultForPoints, quizScore } from './quizAttempt';
import { quizReference } from './quizReference';
import { quizEntryKey, quizReturnAllowed, quizVersion, readQuizReturn, saveQuizReturn } from './quizReturnState';
import './TeamProfile.css';
import './QuizPilot.css';

const LEAGUE_QUIZ = 'liga-gorodov';
const PLURAL = new Intl.PluralRules('ru');
const QUESTION_LABELS = { one: 'вопрос', few: 'вопроса', many: 'вопросов' };
const CORRECT_LABELS = { one: 'верный ответ', few: 'верных ответа', many: 'верных ответов' };
const ERROR_LABELS = { one: 'ошибка', few: 'ошибки', many: 'ошибок' };
const INITIAL_ATTEMPT = { screen: 'start', index: 0, answers: [], reviewOpen: [0], returnReference: null };
const quantity = (value, labels) => `${value} ${labels[PLURAL.select(value)]}`;
const explanationFor = (question, correct) =>
  (correct ? question.success_explanation : question.error_explanation) || question.explanation;

function QuizExplanation({ explanation, outcome, verdict, live = false }) {
  return <div className="hp-quiz-explanation" data-outcome={outcome} role={live ? 'status' : undefined}>
    {verdict && <strong>{verdict}</strong>}
    {explanation && <div dangerouslySetInnerHTML={{ __html: sanitizeHTML(explanation) }} />}
  </div>;
}

function QuizReference({ reference, index, follow }) {
  const material = quizReference(reference);
  if (!material) return null;
  return <div className="mt-3">
    <a className="hp-quiz-button hp-quiz-secondary max-w-full" href={material.href}
      target="_blank" rel="noopener noreferrer" data-quiz-reference={index}
      aria-label={`${material.title}. Материал к вопросу ${index + 1} откроется в новой вкладке`}
      onClick={() => follow(index)} onAuxClick={() => follow(index)} onContextMenu={() => follow(index)}>
      <span className="min-w-0 break-words text-left">{material.title}
        <small className="block text-sm font-normal">Читать по теме в новой вкладке</small>
      </span>
    </a>
  </div>;
}

function QuizOptionContent({ text, outcome, label }) {
  return <>
    <span className="hp-quiz-option-icon" aria-hidden="true">{outcome === 'correct' ? '✓' : outcome === 'wrong' ? '×' : '○'}</span>
    <span>{text}</span>
    {label && <small>{label}</small>}
  </>;
}

function optionFeedback(option, optionIndex, answer, review = false) {
  if (answer === undefined) return {};
  const selected = Array.isArray(answer) ? answer.includes(optionIndex) : optionIndex === answer;
  if (option.correct) return {
    outcome: 'correct',
    label: selected ? (review ? 'Ваш ответ · верно' : 'Ваш ответ') : 'Правильный ответ',
  };
  return selected ? { outcome: 'wrong', label: review ? 'Ваш ответ · неверно' : 'Ваш ответ' } : {};
}

function QuizStart({ quiz, questions, start, heading }) {
  const cover = [quiz.cover_image, quiz.image].find(media => mediaUrl(media) && !isPlaceholderMedia(media));
  const description = quiz.slug === LEAGUE_QUIZ
    ? 'Вспомните команды, наставников и события первых сезонов шоу.' : quiz.description;
  const available = questions.length > 0 && questions.every(question =>
    question && typeof question.question === 'string' &&
    (question.type === 'text' ? typeof question.correct_answer === 'string'
      : Array.isArray(question.options) && question.options.length && question.options.every(option => typeof option?.text === 'string')));
  return <section className="hp-quiz-start" aria-labelledby="quiz-title">
    <div className="hp-quiz-intro">
      <TeamTags tags={quiz.tags} label="Теги квиза" />
      <h1 id="quiz-title" tabIndex={-1} ref={heading}>{quiz.title}</h1>
      {description && <p className="hp-quiz-description">{description}</p>}
      <p className="hp-quiz-start-facts">
        {quantity(questions.length, QUESTION_LABELS)}
        {questions.length > 0 && questions.every(question => question?.type === 'single') && ' · один ответ на вопрос'}
        {quiz.attempts_count > 0 && ` · Пройдено: ${quiz.attempts_count}`}
      </p>
    </div>
    {cover && <figure className="hp-quiz-cover">
      <img src={mediaUrl(cover)} alt={cover.alt || quiz.title}
        onError={({ currentTarget }) => { currentTarget.parentElement.hidden = true; }} />
    </figure>}
    <div className="hp-quiz-start-actions">
      <button type="button" className="hp-quiz-button hp-quiz-primary" onClick={start} disabled={!available}>
        Начать квиз <span aria-hidden="true">→</span>
      </button>
      {!available && <p>Вопросы пока недоступны.</p>}
    </div>
  </section>;
}

function QuizQuestion({ title, question, index, count, answer, select, advance, heading, nextButton, referenceFollow }) {
  const [draft, setDraft] = useState(() => question.type === 'multiple'
    ? (Array.isArray(answer) ? [...answer] : []) : question.type === 'text' && typeof answer === 'string' ? answer : '');
  const answered = answer !== undefined;
  const isMultiple = question.type === 'multiple';
  const isText = question.type === 'text';
  const submittedAnswer = isText ? draft.trim() : draft;
  const correct = answered && isQuizAnswerCorrect(question, answer);
  const counter = `Вопрос ${index + 1} из ${count}`;
  const image = mediaUrl(question.image);
  return <section className="hp-quiz-panel hp-quiz-question" aria-labelledby="quiz-title">
    <h1 className="hp-quiz-name" id="quiz-title">{title}</h1>
    <p className="hp-quiz-counter" aria-hidden="true">{counter}</p>
    <progress className="hp-quiz-progress" value={index + 1} max={count} aria-label={counter} />
    <h2 className="hp-quiz-question-title" id="quiz-question-title" tabIndex={-1} ref={heading}>{question.question}</h2>
    {image && <img className="hp-quiz-question-image" src={image} alt={question.image?.alt || ''} />}
    <form onSubmit={event => {
      event.preventDefault();
      if (!answered && submittedAnswer.length) select(submittedAnswer);
    }}>
      {isText ? <label className="hp-quiz-text-answer">
        <span>Ваш ответ</span>
        <input type="text" value={draft} readOnly={answered} onChange={event => setDraft(event.target.value)} />
      </label> : <div className="hp-quiz-options" role="group" aria-labelledby="quiz-question-title">
      {isMultiple && <p>Выберите все правильные варианты</p>}
      {question.options.map((option, optionIndex) => {
        const feedback = optionFeedback(option, optionIndex, answer);
        const selected = isMultiple && (answered ? answer : draft).includes(optionIndex);
        return <button type="button" key={option.id || optionIndex} className="hp-quiz-option hp-quiz-answer"
          data-outcome={feedback.outcome} aria-pressed={isMultiple ? selected : undefined} disabled={answered} onClick={() => {
            if (!isMultiple) select(optionIndex);
            else setDraft(previous => previous.includes(optionIndex)
              ? previous.filter(choice => choice !== optionIndex) : [...previous, optionIndex]);
          }}>
          <QuizOptionContent text={option.text} {...feedback} />
        </button>;
      })}
      </div>}
      {(isMultiple || isText) && !answered &&
        <button type="submit" className="hp-quiz-button hp-quiz-primary hp-quiz-check"
          disabled={!submittedAnswer.length}>Проверить ответ</button>}
    </form>
    {isText && answered && !correct && <p>Правильный ответ: {question.correct_answer}</p>}
    <QuizExplanation live outcome={answered ? (correct ? 'correct' : 'wrong') : undefined}
      verdict={answered ? (correct ? 'Верно!' : 'Неверно') : undefined}
      explanation={answered ? explanationFor(question, correct) : undefined} />
    {answered && <QuizReference reference={question.reference} index={index} follow={referenceFollow} />}
    <div className="hp-quiz-question-actions">
      <button type="button" className="hp-quiz-button hp-quiz-primary" disabled={!answered} onClick={advance} ref={nextButton}>
        {index + 1 === count ? 'Показать результат' : 'Далее'}
      </button>
    </div>
  </section>;
}

function QuizRing({ score, count }) {
  const percent = score / count * 100;
  return <div className="hp-quiz-ring">
    <svg viewBox="0 0 120 120" aria-hidden="true" focusable="false">
      <circle className="hp-quiz-ring-track" cx="60" cy="60" r="53" />
      {score > 0 && <circle className="hp-quiz-ring-value" cx="60" cy="60" r="53" pathLength="100"
        strokeDasharray={`${percent} 100`} transform="rotate(-90 60 60)" />}
    </svg>
    <div className="hp-quiz-ring-numbers">
      <strong>{score}</strong><span>из {count}</span><span className="hp-quiz-percent">{Math.round(percent)}%</span>
    </div>
  </div>;
}

function QuizReviewItem({ question, answer, index, open, toggle, referenceFollow }) {
  const correct = isQuizAnswerCorrect(question, answer);
  const outcome = correct ? 'correct' : 'wrong';
  const explanation = explanationFor(question, correct);
  const image = mediaUrl(question.image);
  return <details className="hp-quiz-review-item" open={open} onToggle={event => toggle(event.currentTarget.open)}>
    <summary>
      <span className="hp-quiz-review-question">
        <span className="hp-quiz-review-number">Вопрос {index + 1}</span><strong>{question.question}</strong>
      </span>
      <span className="hp-quiz-outcome" data-outcome={outcome}>{correct ? '✓ Верно' : '× Ошибка'}</span>
    </summary>
    <div className="hp-quiz-review-detail">
      {image && <img className="hp-quiz-question-image" src={image} alt={question.image?.alt || ''} loading="lazy" />}
      {question.type === 'text' ? <div>
        <p>Ваш ответ: {answer}</p>
        {!correct && <p>Правильный ответ: {question.correct_answer}</p>}
      </div> : <ul className="hp-quiz-options hp-quiz-review-options">
        {question.options.map((option, optionIndex) => {
          const feedback = optionFeedback(option, optionIndex, answer, true);
          return <li key={option.id || optionIndex} className="hp-quiz-option" data-outcome={feedback.outcome}>
            <QuizOptionContent text={option.text} {...feedback} />
          </li>;
        })}
      </ul>}
      {explanation && <QuizExplanation explanation={explanation} outcome={outcome} />}
      {answer !== undefined && <QuizReference reference={question.reference} index={index} follow={referenceFollow} />}
    </div>
  </details>;
}

function QuizResult({ quiz, questions, results, answers, restart, heading, reviewOpen, toggleReview, referenceFollow }) {
  const [shareStatus, setShareStatus] = useState('');
  const score = quizScore(questions, answers);
  const count = questions.length;
  const featured = quiz.slug === LEAGUE_QUIZ;
  const result = quizResultForPoints(results, score, featured ? undefined : count);
  const [nextQuiz, setNextQuiz] = useState(null);

  useEffect(() => {
    if (featured) return undefined;
    let active = true;
    publicApi.getQuizzes({ status: 'published', limit: 100 })
      .then(({ data }) => {
        if (!active) return;
        const items = (data.items || []).filter(item => item.slug && item.title);
        const index = items.findIndex(item => item.slug === quiz.slug);
        const next = items[index + 1] || items[0];
        if (next && next.slug !== quiz.slug) setNextQuiz(next);
      })
      .catch(() => {});
    return () => { active = false; };
  }, [featured, quiz.slug]);

  const recommendation = featured ? { slug: 'improkom', title: 'Импровизация. Команды' } : nextQuiz;
  const nextPath = recommendation ? `/quizzes/${encodeURIComponent(recommendation.slug)}` : '/quizzes';

  async function share() {
    setShareStatus('');
    const url = new URL(`/quizzes/${encodeURIComponent(quiz.slug)}`, window.location.origin).href;
    const text = `Мой результат в квизе «${quiz.title}» на Humorpedia — ${score} из ${count}.`;
    try {
      if (await sharePage(quiz.title, { text, url })) setShareStatus('Результат и ссылка скопированы');
    } catch {
      window.prompt('Скопируйте результат и ссылку', `${text}\n${url}`);
    }
  }

  return <section className="hp-quiz-panel hp-quiz-results" aria-labelledby="quiz-title">
    <h1 className="hp-quiz-name" id="quiz-title" tabIndex={-1} ref={heading}>Результат квиза</h1>
    <p className="hp-quiz-result-caption">{quiz.title}</p>
    <div className="hp-quiz-result-hero">
      <QuizRing score={score} count={count} />
      <div>
        <h2>{result?.title || 'Результат'}</h2>
        <p>{quantity(score, CORRECT_LABELS)} · {quantity(count - score, ERROR_LABELS)}</p>
        {result?.description && <p>{result.description}</p>}
      </div>
    </div>
    <div className="hp-quiz-result-actions">
      <button type="button" className="hp-quiz-button hp-quiz-secondary" onClick={share}>Поделиться</button>
      <Link className="hp-quiz-button hp-quiz-primary" to={nextPath}
        aria-label={recommendation ? `Следующий квиз — ${recommendation.title}` : undefined}>
        {recommendation ? 'Следующий квиз' : 'Все квизы'} <span aria-hidden="true">→</span>
      </Link>
      <button type="button" className="hp-quiz-retry" onClick={restart}>Пройти ещё раз</button>
    </div>
    <p className="hp-quiz-share-status" role="status">{shareStatus}</p>
    <section className="hp-quiz-review" aria-labelledby="quiz-review-title">
      <h2 id="quiz-review-title">Разбор ответов</h2>
      {questions.map((question, index) =>
        <QuizReviewItem key={question.id || index} question={question} answer={answers[index]} index={index}
          open={reviewOpen.includes(index)} toggle={open => toggleReview(index, open)} referenceFollow={referenceFollow} />)}
    </section>
  </section>;
}

function QuizAttemptView({ quiz, questions, results, additionalContent, entry, version, navigationType }) {
  const [restored] = useState(() => readQuizReturn(entry, quiz.slug, version, questions, quizReturnAllowed(entry, navigationType)));
  const [attempt, setAttempt] = useState(() => restored || INITIAL_ATTEMPT);
  const { screen, index, answers } = attempt;
  const stage = useRef(null);
  const heading = useRef(null);
  const nextButton = useRef(null);
  const previousView = useRef(null);
  const currentAnswer = answers[index];
  const previousAnswer = useRef(currentAnswer);
  const count = questions.length;

  useEffect(() => { saveQuizReturn(entry, quiz.slug, version, attempt); }, [entry, quiz.slug, version, attempt]);

  function referenceFollow(questionIndex) {
    const next = { ...attempt, returnReference: questionIndex };
    saveQuizReturn(entry, quiz.slug, version, next);
    setAttempt(next);
  }

  function toggleReview(questionIndex, open) {
    setAttempt(current => {
      if (current.reviewOpen.includes(questionIndex) === open) return current;
      return { ...current, reviewOpen: open ? [...current.reviewOpen, questionIndex]
        : current.reviewOpen.filter(value => value !== questionIndex) };
    });
  }

  useLayoutEffect(() => {
    const header = stage.current.closest('.hp-p4')?.querySelector('.hp-p4-header');
    if (!header) return undefined;
    const measure = () => stage.current?.style.setProperty('--hp-quiz-header-height', `${header.offsetHeight}px`);
    measure();
    const observer = window.ResizeObserver ? new window.ResizeObserver(measure) : null;
    observer?.observe(header);
    return () => observer?.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (!restored) return;
    const reference = Number.isInteger(restored.returnReference)
      ? stage.current.querySelector(`[data-quiz-reference="${restored.returnReference}"]`) : null;
    const target = reference || heading.current;
    const focus = () => {
      target?.focus({ preventScroll: true });
      target?.scrollIntoView?.({ block: 'nearest' });
    };
    // The server-rendered page stays visible while React mounts inside a hidden root.
    const root = stage.current.closest('#root');
    if (!root?.hidden) {
      focus();
      return;
    }
    const observer = new MutationObserver(() => {
      if (root.hidden) return;
      observer.disconnect();
      if (target?.isConnected) focus();
    });
    observer.observe(root, { attributes: true, attributeFilter: ['hidden'] });
    return () => observer.disconnect();
  }, [restored]);

  useLayoutEffect(() => {
    const view = `${screen}-${index}`;
    if (previousView.current !== null && previousView.current !== view) {
      heading.current?.focus({ preventScroll: true });
      stage.current.scrollIntoView?.({ block: 'start' });
    }
    previousView.current = view;
  }, [screen, index]);

  useLayoutEffect(() => {
    // A restored answer is already on screen. Only a new selection moves focus to Next.
    if (previousAnswer.current === currentAnswer) return;
    previousAnswer.current = currentAnswer;
    if (screen !== 'question' || currentAnswer === undefined) return;
    nextButton.current?.focus({ preventScroll: true });
    nextButton.current?.scrollIntoView?.({ block: 'nearest' });
  }, [screen, index, currentAnswer]);

  function select(option) {
    setAttempt(current => current.screen === 'question' && current.index === index && current.answers[index] === undefined
      ? { ...current, answers: [...current.answers, option] } : current);
  }

  function advance() {
    setAttempt(current => {
      if (current.screen !== 'question' || current.index !== index || current.answers[index] === undefined) return current;
      return index + 1 === count ? { ...current, screen: 'result', returnReference: null }
        : { ...current, index: index + 1, returnReference: null };
    });
  }

  return <div className="hp-team-profile-page hp-quiz-page" data-screen={screen}>
    <nav className="hp-team-crumbs" aria-label="Хлебные крошки">
      <ol>
        <li><Link to="/">Главная</Link><span aria-hidden="true">›</span></li>
        <li><Link to="/quizzes">Квизы</Link><span aria-hidden="true">›</span></li>
        <li aria-current="page">{quiz.title}</li>
      </ol>
    </nav>
    <div className="hp-quiz-stage" ref={stage}>
      {screen === 'start' && <>
        <QuizStart quiz={quiz} questions={questions} heading={heading}
          start={() => setAttempt(current => current.screen === 'start' ? { ...current, screen: 'question' } : current)} />
        {additionalContent}
      </>}
      {screen === 'question' && <QuizQuestion key={index} title={quiz.title} question={questions[index]} index={index} count={count}
        answer={currentAnswer} select={select} advance={advance} heading={heading} nextButton={nextButton} referenceFollow={referenceFollow} />}
      {screen === 'result' && <QuizResult quiz={quiz} questions={questions} results={results} answers={answers}
        restart={() => setAttempt(INITIAL_ATTEMPT)} heading={heading} reviewOpen={attempt.reviewOpen}
        toggleReview={toggleReview} referenceFollow={referenceFollow} />}
    </div>
  </div>;
}


export default function QuizPilot(props) {
  const location = useLocation();
  const navigationType = useNavigationType();
  const path = location.pathname + location.search + location.hash;
  const routerEntry = location.key && location.key !== 'default' ? `router:${location.key}` : null;
  const [defaultEntry, setDefaultEntry] = useState(null);
  useLayoutEffect(() => {
    if (!location.key || location.key === 'default') setDefaultEntry({ path: location.pathname + location.search + location.hash, key: quizEntryKey(location) });
  }, [location]);
  const entry = routerEntry || (defaultEntry?.path === path ? defaultEntry.key : null);
  const version = useMemo(() => quizVersion(props.quiz, props.questions), [props.quiz, props.questions]);
  return <QuizAttemptView key={`${entry || 'untracked'}:${props.quiz.slug}:${version}`} {...props}
    entry={entry} version={version} navigationType={navigationType} />;
}
