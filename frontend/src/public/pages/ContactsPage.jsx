import { useRef, useState } from 'react';
import { usePublicPageReady } from '../utils/htmlPilot';
import { Mail, Send } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PageBreadcrumbs } from '../design-p4/PageFamily';
import FeedbackConsentField, {
  FEEDBACK_CONSENT_REQUIRED, FEEDBACK_CONSENT_VERSION, FEEDBACK_VALIDATION_ERROR,
} from '../components/FeedbackConsentField';
import { publicApi } from '../utils/api';

export default function ContactsPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [submitting, setSubmitting] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState('');
  usePublicPageReady();
  const handleSubmit = async (event) => {
    event.preventDefault();
    if (pending.current) return;
    setError('');
    setReceipt('');
    const form = event.currentTarget;
    const fields = new FormData(form);
    const senderName = fields.get('name').trim();
    const subject = fields.get('subject').trim();
    const message = fields.get('message').trim();
    if (!senderName || !subject || message.length < 3) {
      setError('Укажите имя, тему и сообщение из трёх или более символов.');
      return;
    }
    if (!fields.has('consent_accepted')) {
      setError(FEEDBACK_CONSENT_REQUIRED);
      return;
    }

    pending.current = true;
    setSubmitting(true);
    try {
      const response = await publicApi.createCorrectionSuggestion({
        page_path: '/contacts',
        page_title: 'Контакты',
        section: subject,
        sender_name: senderName,
        email: fields.get('email').trim(),
        message,
        website: fields.get('website'),
        consent_accepted: true,
        consent_version: FEEDBACK_CONSENT_VERSION,
      });
      const id = response.data?.id;
      if (response.status !== 202 || response.data?.accepted !== true || typeof id !== 'string' || !id.trim()) {
        setError('Не удалось подтвердить приём обращения. Попробуйте ещё раз.');
        return;
      }
      form.reset();
      setReceipt(id);
    } catch (requestError) {
      const status = requestError.response?.status;
      if (status === 429) setError('Слишком много сообщений. Попробуйте отправить обращение позже.');
      else if (status === 422) setError(FEEDBACK_VALIDATION_ERROR);
      else if (!status) setError('Не удалось подтвердить приём обращения. Попробуйте ещё раз.');
      else setError('Не удалось отправить обращение. Попробуйте ещё раз.');
    } finally {
      pending.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className={designPilot ? 'hp-family-page' : 'max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8'}>
      {/* Breadcrumb */}
      {designPilot ? <PageBreadcrumbs current="Контакты" /> : <nav className="mb-6">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li>/</li>
          <li className="text-gray-900">Контакты</li>
        </ol>
      </nav>}

      <h1 className="text-3xl font-bold mb-8">Контакты</h1>

      <div className="grid md:grid-cols-2 gap-8">
        {/* Contact Info */}
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Свяжитесь с нами</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-start gap-3">
                <Mail className="h-5 w-5 text-blue-600 mt-0.5" />
                <div>
                  <div className="font-medium">Редакция</div>
                  <a href="mailto:admin@humorpedia.ru" className="text-blue-600 hover:underline">
                    admin@humorpedia.ru
                  </a>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <Mail className="h-5 w-5 text-blue-600 mt-0.5" />
                <div>
                  <div className="font-medium">Реклама и сотрудничество</div>
                  <a href="mailto:marketing@humorpedia.ru" className="text-blue-600 hover:underline">
                    marketing@humorpedia.ru
                  </a>
                </div>
              </div>
              
              <div className="flex items-start gap-3">
                <svg className="h-5 w-5 text-blue-600 mt-0.5" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M15.684 0H8.316C1.592 0 0 1.592 0 8.316v7.368C0 22.408 1.592 24 8.316 24h7.368C22.408 24 24 22.408 24 15.684V8.316C24 1.592 22.408 0 15.684 0zm3.692 17.123h-1.744c-.66 0-.862-.523-2.049-1.713-1.033-1.001-1.49-1.135-1.744-1.135-.356 0-.458.102-.458.593v1.575c0 .424-.135.678-1.253.678-1.846 0-3.896-1.118-5.335-3.202C4.624 10.857 4 8.684 4 8.245c0-.254.102-.491.593-.491h1.744c.44 0 .61.203.78.677.863 2.49 2.303 4.675 2.896 4.675.22 0 .322-.102.322-.66V9.721c-.068-1.186-.695-1.287-.695-1.71 0-.204.17-.407.44-.407h2.744c.373 0 .508.203.508.643v3.473c0 .372.17.508.271.508.22 0 .407-.136.813-.542 1.254-1.406 2.151-3.574 2.151-3.574.119-.254.322-.491.763-.491h1.744c.525 0 .644.27.525.643-.22 1.017-2.354 4.031-2.354 4.031-.186.305-.254.44 0 .78.186.254.796.779 1.203 1.253.745.847 1.32 1.558 1.473 2.049.17.474-.085.716-.576.716z"/>
                </svg>
                <div>
                  <div className="font-medium">ВКонтакте</div>
                  <a href="https://vk.com/humorpedia" target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline">
                    vk.com/humorpedia
                  </a>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <svg className="h-5 w-5 text-blue-600 mt-0.5" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/>
                </svg>
                <div>
                  <div className="font-medium">Telegram</div>
                  <a href="https://t.me/humorpedia_ru" target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline">
                    t.me/humorpedia_ru
                  </a>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>О проекте</CardTitle>
            </CardHeader>
            <CardContent>
              <p>Humorpedia — авторская энциклопедия российского юмора и КВН.</p>
              <Link to="/about" className="underline">Подробнее о проекте</Link>
            </CardContent>
          </Card>
        </div>

        {/* Contact Form */}
        <Card>
          <CardHeader>
            <CardTitle>Напишите нам</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="mb-4 text-sm text-muted-foreground">
              Сообщение поступит в редакцию, а после отправки вы получите номер обращения.
              {' '}<Link to="/policy" className="underline">Как мы используем данные</Link>
            </p>
            <form onSubmit={handleSubmit} className="space-y-4" aria-busy={submitting}>
              <div className="space-y-2">
                <Label htmlFor="name">Ваше имя</Label>
                <Input id="name" name="name" autoComplete="name" placeholder="Иван Иванов" maxLength={120} disabled={submitting} required />
              </div>
              
              <div className="space-y-2">
                <Label htmlFor="email">Email</Label>
                <Input id="email" name="email" type="email" autoComplete="email" placeholder="ivan@example.com" aria-describedby="contact-email-note" disabled={submitting} required />
                <p id="contact-email-note" className="text-xs text-muted-foreground">Редакция использует адрес для ответа по этому обращению.</p>
              </div>
              
              <div className="space-y-2">
                <Label htmlFor="subject">Тема</Label>
                <Input id="subject" name="subject" placeholder="Тема сообщения" maxLength={120} disabled={submitting} required />
              </div>
              
              <div className="space-y-2">
                <Label htmlFor="message">Сообщение</Label>
                <Textarea id="message" name="message" placeholder="Ваше сообщение..." rows={5} minLength={3} maxLength={5000} disabled={submitting} required />
              </div>
              <div hidden>
                <Label htmlFor="contact-website">Сайт</Label>
                <Input id="contact-website" name="website" autoComplete="off" tabIndex={-1} />
              </div>

              <FeedbackConsentField contactForm disabled={submitting} />

              {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
              {receipt && <div role="status" className="space-y-1 text-sm">
                <p className="font-medium">Обращение принято редакцией.</p>
                <p>Номер обращения <code className="break-all">{receipt}</code></p>
              </div>}

              <Button type="submit" className="w-full" disabled={submitting}>
                <Send className="mr-2 h-4 w-4" />{submitting ? 'Отправляем…' : 'Отправить'}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
