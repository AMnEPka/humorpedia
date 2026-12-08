import { Link } from 'react-router-dom';
import ServicePage from '../components/ServicePage';

export default function AboutPage() {
  return (
    <ServicePage title="О проекте">
      <p>Humorpedia — авторская энциклопедия российского юмора и КВН. Мы собираем в одном месте сведения о комиках, командах, телешоу и их сезонах.</p>
      <h2>Что можно найти</h2>
      <p>На страницах энциклопедии собраны биографии, составы команд, хронологии выступлений, результаты игр и сезонов. Начать знакомство можно с разделов <Link to="/people">«Люди»</Link>, <Link to="/teams">«Команды»</Link> или <Link to="/shows">«Шоу»</Link>.</p>
      <p>Мы также публикуем <Link to="/news">новости</Link> и <Link to="/articles">статьи</Link>, проводим опросы и делаем <Link to="/quizzes">квизы</Link>.</p>
      <h2>Связаться с редакцией</h2>
      <p>Если заметили ошибку, воспользуйтесь кнопкой «Предложить исправление» на странице материала. Для вопросов и предложений есть форма в разделе <Link to="/contacts">«Контакты»</Link>.</p>
    </ServicePage>
  );
}
