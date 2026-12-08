import { teamUrl } from '@/utils/teams';

export const contentTypeLabels = {
  person: 'Люди', team: 'Команды', show: 'Шоу', article: 'Статьи', news: 'Новости',
  wiki: 'Вики', section: 'Разделы', kvn: 'КВН', city: 'Города', quiz: 'Квизы',
  content: 'Содержимое', page: 'Страницы',
};

export const searchFilterTypes = ['person', 'team', 'show', 'article', 'news', 'kvn', 'content'];

const prefixes = { person: 'people', city: 'city', article: 'articles', news: 'news', quiz: 'quizzes' };

export function getItemPath(item, type) {
  if (item.path?.startsWith('/') && !item.path.startsWith('//')) return item.path;
  const slug = item.slug || item._id;
  const fullPath = (item.full_path || '').replace(/^\/+/, '');
  if (type === 'team') return teamUrl(item) || `/kvn/teams/${slug}`;
  if (type === 'show') return `/shows/${fullPath || slug}`;
  if (type === 'kvn') return fullPath ? `/${fullPath}` : `/kvn/${slug}`;
  if (type === 'section' || type === 'wiki') return fullPath ? `/${fullPath}` : null;
  return prefixes[type] && slug ? `/${prefixes[type]}/${slug}` : null;
}

export function getItemTitle(item, type) {
  if (type === 'person') return item.full_name || item.title;
  return item.title || item.name;
}
