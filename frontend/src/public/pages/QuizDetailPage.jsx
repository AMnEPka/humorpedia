import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { publicApi } from '../utils/api';
import { Button } from '@/components/ui/button';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { usePageTitle } from '@/utils/pageTitle';
import { ModuleList } from '../components/ModuleRenderer';
import PageLoading from '../components/PageLoading';
import QuizPilot from '../design-p4/QuizPilot';
import { quizScore } from '../design-p4/quizAttempt';
export function getQuizModuleData(modules = []) {
  const questionsModule = modules.find(module => module.type === 'quiz_questions' && module.visible !== false);
  const resultsModule = modules.find(module => module.type === 'quiz_results' && module.visible !== false);
  return {
    questions: questionsModule?.data?.questions || [],
    results: resultsModule?.data?.results || []
  };
}
export function QuizAdditionalModules({
  modules = []
}) {
  return <ModuleList modules={modules.filter(module => !['quiz_questions', 'quiz_results'].includes(module.type))} />;
}
export default function QuizDetailPage() {
  const {
    slug
  } = useParams();
  return <QuizDetail key={slug} slug={slug} />;
}
function QuizDetail({
  slug
}) {
  const [quiz, setQuiz] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  usePageTitle(quiz?.title || (loading ? 'Квиз' : error ? 'Квиз не найден' : 'Квиз'));

  // Quiz state
  const [questions, setQuestions] = useState([]);
  const [results, setResults] = useState([]);
  const [currentQuestion, setCurrentQuestion] = useState(0);
  const [answers, setAnswers] = useState({});
  const [textAnswer, setTextAnswer] = useState('');
  const [showResult, setShowResult] = useState(false);
  const [score, setScore] = useState(0);
  const [quizStarted, setQuizStarted] = useState(false);
  const [finalAnswers, setFinalAnswers] = useState({}); // Store final answers for results display

  usePublicPageReady({
    loading,
    error: error
  });
  useEffect(() => {
    let active = true;
    publicApi.getQuiz(slug).then(res => {
      if (!active) return;
      setQuiz(res.data);
      const moduleData = getQuizModuleData(res.data.modules || []);
      setQuestions(moduleData.questions);
      setResults(moduleData.results);
    }).catch(() => {
      if (active) setError('Квиз не найден');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [slug]);
  const currentQ = questions[currentQuestion];
  const progress = questions.length > 0 ? (currentQuestion + 1) / questions.length * 100 : 0;
  const calculateScoreWithAnswers = finalAns => {
    setFinalAnswers(finalAns);
    setScore(quizScore(questions, finalAns));
    setShowResult(true);
  };
  if (loading) return <PageLoading height="min-h-[400px]" color="text-primary" />;
  if (error || !quiz) {
    return <div className="container max-w-2xl mx-auto py-12">
        <Alert variant="destructive">
          <AlertTitle>Ошибка</AlertTitle>
          <AlertDescription>{error || 'Квиз не найден'}</AlertDescription>
        </Alert>
        <Button asChild className="mt-4">
          <Link to="/quizzes">← К списку квизов</Link>
        </Button>
      </div>;
  }
  {
    return <QuizPilot quiz={quiz} questions={questions} results={results} additionalContent={<QuizAdditionalModules modules={quiz.modules || []} />} />;
  }

  // Start screen
}
