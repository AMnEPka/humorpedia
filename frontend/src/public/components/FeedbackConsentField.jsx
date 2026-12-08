import { useId } from 'react';

export const FEEDBACK_CONSENT_VERSION = '2026-11-17-local';
export const FEEDBACK_CONSENT_REQUIRED = 'Отметьте согласие на обработку персональных данных.';
export const FEEDBACK_VALIDATION_ERROR = 'Проверьте заполнение формы и согласие. Если текст согласия обновился, перезагрузите страницу.';

export default function FeedbackConsentField({ contactForm = false, disabled = false }) {
  const id = useId();
  const fields = contactForm
    ? 'имя, email, тему и текст обращения'
    : 'адрес и заголовок страницы, раздел, описание правки, а также источник и email, если я их указал';

  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-start gap-2">
        <input
          className="mt-0.5 h-4 w-4 shrink-0 accent-primary"
          id={id}
          name="consent_accepted"
          type="checkbox"
          disabled={disabled}
          required
        />
        <label className="cursor-pointer font-medium" htmlFor={id}>Даю согласие на обработку персональных данных</label>
      </div>
      <details className="text-muted-foreground">
        <summary className="w-fit cursor-pointer underline">Текст согласия</summary>
        <div className="mt-2 space-y-2">
          <p>
            Я даю оператору Humorpedia согласие обрабатывать {fields} для рассмотрения обращения,
            проверки предложенной правки и ответа. Обработка включает получение, запись, хранение,
            просмотр, использование, уточнение, блокирование и удаление этих данных.
          </p>
          <p>
            Согласие действует до завершения обработки обращения или до отзыва. Через 90 дней после получения
            редакция проверяет, нужно ли продолжать работу с открытым обращением. После закрытия обращение
            удаляется из рабочей базы в течение 14 календарных дней.
          </p>
          <p>
            Согласие можно отозвать обращением к оператору. Имя или наименование и адрес оператора,
            а также канал для отзыва согласия уточняются перед запуском.
          </p>
        </div>
      </details>
    </div>
  );
}
