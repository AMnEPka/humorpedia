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

export function quizResultForPoints(results, score, questionCount) {
  const percentage = questionCount > 0 ? (score / questionCount) * 100 : NaN;
  return results.find(({ min_score, max_score }) =>
    (min_score <= score && max_score >= score) ||
    (min_score <= percentage && max_score >= percentage)) || results.at(-1);
}
