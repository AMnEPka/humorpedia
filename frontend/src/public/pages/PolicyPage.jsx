import { usePublicPageReady } from '../utils/htmlPilot';
import { Link } from 'react-router-dom';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PageBreadcrumbs } from '../design-p4/PageFamily';

export default function PolicyPage() {
  const { enabled: designPilot } = useDesignPilot();
  usePublicPageReady();
  return (
    <div className={designPilot ? 'hp-family-page hp-family-page--reading' : 'max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8'}>
      {/* Breadcrumb */}
      {designPilot ? <PageBreadcrumbs current="Политика конфиденциальности" /> : <nav className="mb-6">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li>/</li>
          <li className="text-gray-900">Политика конфиденциальности</li>
        </ol>
      </nav>}

      <h1 className="text-3xl font-bold text-gray-900 mb-8">Политика конфиденциальности</h1>

      <div className="prose prose-blue max-w-none">
        <h2>1. Общие положения</h2>
        <p>
          Настоящая политика конфиденциальности персональных данных (далее – Политика конфиденциальности) 
          действует в отношении всей информации, которую сайт Humorpedia может получить о Пользователе 
          во время использования сайта.
        </p>

        <h2>2. Сбор информации</h2>
        <p>
          Мы собираем информацию, которую вы предоставляете нам добровольно при регистрации, 
          при отправке сообщений и предложений правок, а также автоматически собираемую информацию о вашем визите.
        </p>

        <h2>3. Использование информации</h2>
        <p>
          Собранная информация используется для предоставления услуг, улучшения качества сервиса 
          и связи с пользователями. Email, указанный в предложении правки, используется только для ответа
          по этому обращению и не публикуется на сайте.
        </p>

        <h2>4. Защита данных</h2>
        <p>
          Мы принимаем необходимые меры для защиты ваших персональных данных от несанкционированного 
          доступа, изменения, раскрытия или уничтожения.
        </p>

        <h2>5. Контактная информация</h2>
        <p>
          Если у вас есть вопросы относительно нашей политики конфиденциальности, вы можете 
          связаться с нами по электронной почте: <a href="mailto:info@humorpedia.ru">info@humorpedia.ru</a>
        </p>

        <p className="text-sm text-gray-500 mt-8">
          Последнее обновление: январь 2025
        </p>
      </div>
    </div>
  );
}
