const normalizeTextAnswer = value => (typeof value === 'string' ? value : '').toLowerCase().trim();

export function isQuizAnswerCorrect(question, answer) {
  if (question.type === 'text') return normalizeTextAnswer(answer) === normalizeTextAnswer(question.correct_answer);
  if (question.type === 'multiple') {
    const correct = (question.options || []).flatMap((option, index) => option.correct ? [index] : []);
    const selected = Array.isArray(answer) ? [...answer].sort((first, second) => first - second) : [];
    return selected.length === correct.length && selected.every((index, position) => index === correct[position]);
  }
  return answer === question.options?.findIndex(option => option.correct);
}

export function quizScore(questions, answers) {
  return questions.reduce((total, question, index) => total + Number(isQuizAnswerCorrect(question, answers[index])), 0);
}

export function quizResultForPoints(results, score) {
  return results.find(result => result.min_score <= score && result.max_score >= score) || results.at(-1);
}

export function supportsQuizPilot(questions) {
  return Array.isArray(questions) && questions.length > 0 && questions.every(question =>
    question?.type === 'single' && typeof question.question === 'string' &&
    Array.isArray(question.options) && question.options.length > 1 &&
    question.options.every(option => typeof option?.text === 'string') &&
    question.options.filter(option => option.correct).length === 1);
}
