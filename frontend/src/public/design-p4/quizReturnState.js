const STORAGE_PREFIX = 'humorpedia.quiz-return.v1:';
const ENTRY_FIELD = '__humorpediaQuizEntry';
const visited = new Set();
const memory = new Map();

export function quizVersion(quiz, questions) {
  return JSON.stringify([quiz._id || quiz.id || quiz.slug, questions.map(question => [
    question.id, question.question, question.type, question.correct_answer,
    question.options?.map(option => [option.id, option.text, option.correct]),
  ])]);
}

export function quizEntryKey(location, browserWindow = globalThis.window) {
  if (location.key && location.key !== 'default') return `router:${location.key}`;
  try {
    // A MemoryRouter/preview must not borrow the real browser's unrelated entry.
    if (browserWindow.location.pathname + browserWindow.location.search + browserWindow.location.hash
        !== location.pathname + (location.search || '') + (location.hash || '')) return null;
    const current = browserWindow.history.state;
    if (current !== null && (typeof current !== 'object' || Array.isArray(current))) return null;
    let token = current?.[ENTRY_FIELD];
    if (typeof token !== 'string' || !/^[\w-]+$/u.test(token)) {
      token = browserWindow.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      browserWindow.history.replaceState({ ...current, [ENTRY_FIELD]: token }, '');
    }
    return `document:${token}`;
  } catch {
    return null;
  }
}

export function quizReturnAllowed(entry, navigationType, browserWindow = globalThis.window) {
  if (!entry || navigationType !== 'POP') return false;
  if (visited.has(entry)) return true;
  try { return browserWindow.performance.getEntriesByType('navigation')[0]?.type === 'back_forward'; }
  catch { return false; }
}

function storageKey(entry, quizSlug) {
  return `${STORAGE_PREFIX}${encodeURIComponent(entry)}:${encodeURIComponent(quizSlug)}`;
}

function validAnswer(question, answer) {
  if (question.type === 'text') return typeof answer === 'string' && Boolean(answer.trim());
  const validIndex = value => Number.isInteger(value) && value >= 0 && value < (question.options?.length || 0);
  if (question.type === 'multiple') return Array.isArray(answer) && answer.length > 0
    && new Set(answer).size === answer.length && answer.every(validIndex);
  return validIndex(answer);
}

export function validQuizAttempt(attempt, questions) {
  if (!attempt || !['start', 'question', 'result'].includes(attempt.screen)
      || !Number.isInteger(attempt.index) || attempt.index < 0 || !Array.isArray(attempt.answers)) return false;
  const count = questions.length;
  if (attempt.answers.length > count || !attempt.answers.every((answer, index) => validAnswer(questions[index], answer))) return false;
  if (attempt.screen === 'start') return attempt.index === 0 && attempt.answers.length === 0;
  if (!count || attempt.index >= count) return false;
  return attempt.screen === 'result' ? attempt.answers.length === count && attempt.index === count - 1
    : attempt.answers.length === attempt.index || attempt.answers.length === attempt.index + 1;
}

export function readQuizReturn(entry, quizSlug, version, questions, allowed, browserWindow = globalThis.window) {
  if (!entry || !allowed) return null;
  const key = storageKey(entry, quizSlug);
  let raw;
  try { raw = browserWindow.sessionStorage.getItem(key); }
  catch { raw = memory.get(key); }
  try {
    const stored = JSON.parse(raw || 'null');
    if (stored?.version !== version || !validQuizAttempt(stored.attempt, questions)) return null;
    const attempt = stored.attempt;
    const reviewOpen = Array.isArray(attempt.reviewOpen) ? [...new Set(attempt.reviewOpen)]
      .filter(index => Number.isInteger(index) && index >= 0 && index < questions.length) : [0];
    const reference = Number.isInteger(attempt.returnReference) && attempt.returnReference >= 0
      && attempt.returnReference < attempt.answers.length ? attempt.returnReference : null;
    return { screen: attempt.screen, index: attempt.index, answers: attempt.answers,
      reviewOpen, returnReference: reference };
  } catch {
    return null;
  }
}

export function saveQuizReturn(entry, quizSlug, version, attempt, browserWindow = globalThis.window) {
  if (!entry) return;
  try {
    const key = storageKey(entry, quizSlug);
    const value = JSON.stringify({ version, attempt });
    memory.set(key, value);
    visited.add(entry);
    try { browserWindow.sessionStorage.setItem(key, value); } catch { /* Back can still restore within this document. */ }
  } catch { /* Browser storage is optional for taking a quiz. */ }
}
