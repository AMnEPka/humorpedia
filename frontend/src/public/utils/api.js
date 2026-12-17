import { isHtmlPilotEnabled } from './htmlPilot';
import axios from 'axios';
import { getApiBase } from '../../utils/apiBase';

const API_BASE_URL = getApiBase();
if (typeof window !== 'undefined') console.log('[Public API] API_BASE_URL:', API_BASE_URL);

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

const standalonePollConfig = { withCredentials: true, timeout: 10000, headers: { 'X-Humorpedia-Poll': 'standalone' } };
const homePollConfig = { withCredentials: true, timeout: 10000, headers: { 'X-Humorpedia-Poll': 'home' } };
let pollRead = Promise.resolve();
let pollSessionInitialized = false;

function readPoll(path, config) {
  const request = async () => {
    if (!pollSessionInitialized && config === standalonePollConfig) {
      // The old home-only cookie is sent only to endpoints under /polls/home.
      await api.get('/polls/home/session', homePollConfig);
      pollSessionInitialized = true;
    }
    const response = await api.get(path, config);
    pollSessionInitialized = true;
    return response;
  };
  // Concurrent initial reads must not replace one another's new browser cookie.
  if (typeof navigator !== 'undefined' && navigator.locks?.request) {
    return navigator.locks.request('humorpedia-poll-identity', request);
  }
  const next = pollRead.then(request);
  pollRead = next.catch(() => {});
  return next;
}

// Public API - no auth required
export const publicApi = {
  getHomepage: () => api.get('/homepage'),
  getHomeData: params => api.get('/homepage/data', { params }),
  getEpisodeArchive: (archiveKey, params) => api.get(`/show-episodes/archives/${encodeURIComponent(archiveKey)}`, { params }),
  getShowEpisode: (id) => api.get(`/show-episodes/episodes/${encodeURIComponent(id)}`),
  lookupRedirect: (path) => api.get('/redirects/lookup', { params: { path } }),
  createCorrectionSuggestion: (data) => api.post('/correction-suggestions', data, { timeout: 10000 }),
  getPersonShows: (id) => api.get(`/show-appearances/people/${id}`),
  getTeamProjects: (idOrSlug) => api.get(`/show-appearances/teams/${encodeURIComponent(idOrSlug)}/projects`),
  // News
  getNews: (params) => api.get('/content/news', { params }),
  getNewsItem: (slug) => api.get(`/content/news/${slug}`),
  
  // Articles
  getSupportPage: () => api.get('/content/pages/support', {
    params: isHtmlPilotEnabled() ? { include_page_metadata: 1 } : {}
  }),
  getArticles: (params) => api.get('/content/articles', { params }),
  getArticle: (slug) => isHtmlPilotEnabled()
    ? api.get(`/content/articles/${slug}`, { params: { include_page_metadata: 1 } })
    : api.get(`/content/articles/${slug}`),
  getPopularArticles: (limit = 5) => api.get('/content/articles', { params: { limit, sort: '-rating' } }),
  getRandomArticle: () => api.get('/content/articles/random'),
  getRandomContent: (type, params) => api.get(`/random/${type}`, { params }),
  getRecommendations: (contentType, contentId, limit) => api.get('/recommendations', {
    params: { content_type: contentType, content_id: contentId, ...(limit ? { limit } : {}) }
  }),
  getRelatedNews: (entityType, entityId) => api.get(
    `/related-news/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`
  ),
  
  // People
  getPeople: (params) => api.get('/content/people', { params }),
  getPerson: (slug) => isHtmlPilotEnabled()
    ? api.get(`/content/people/${slug}`, { params: { include_page_metadata: 1 } })
    : api.get(`/content/people/${slug}`),

  // Турниры, сезоны, составы (перекрёстные ссылки)
  getTeamParticipations: (idOrSlug, games = true) => api.get(`/competitions/teams/${idOrSlug}/participations`, { params: { games } }),
  getTeamMembers: (idOrSlug) => api.get(`/competitions/teams/${idOrSlug}/members`),
  getPersonCareer: (idOrSlug) => api.get(`/competitions/people/${idOrSlug}/career`),
  
  // Teams
  getTeams: (params) => api.get('/content/teams', { params }),
  getTeam: (slug) => api.get(`/content/teams/${slug}`),
  getTeamByPath: (path) => api.get(`/content/teams/by-path/${path}`),
  getTeamsByCategory: (category, params) => api.get('/content/teams', { params: { ...params, team_type: category } }),
  
  // Shows
  getShows: (params) => api.get('/content/shows', { params }),
  getShow: (slug) => api.get(`/content/shows/${slug}`),
  getShowByPath: (path) => api.get(`/content/shows/by-path/${path}`),
  getShowChildren: (parentSlug) => api.get(`/content/shows/${parentSlug}/children`),
  
  // Quizzes
  getQuizzes: (params) => api.get('/content/quizzes', { params }),
  getQuiz: (slug) => api.get(`/content/quizzes/${slug}`, { params: { references: true } }),
  
  // Sections
  getSections: (params) => api.get('/sections', { params }),
  getSectionNavigation: (config) => api.get('/sections/navigation/main', config),
  getSectionsTree: (params) => api.get('/sections/tree', { params }),
  getSection: (idOrSlug) => api.get(`/sections/${idOrSlug}`),
  getSectionByPath: (path) => {
    // Удаляем ведущие и замыкающие слеши:
    // /kvn/vl-kvn и /kvn/vl-kvn/ обрабатываются одинаково
    const cleanPath = path
      .replace(/^\/+/, '')   // leading slashes
      .replace(/\/+$/, '');  // trailing slashes
    return api.get(`/sections/path/${cleanPath}`);
  },
  getSectionChildren: (sectionId, params) => api.get(`/sections/${sectionId}/children`, { params }),
  
  // KVN
  getKvn: (slugOrId) => api.get(`/content/kvn/${slugOrId}`),
  getKvnByPath: (path) => {
    const cleanPath = path
      .replace(/^\/+/, '')   // leading slashes
      .replace(/\/+$/, '');  // trailing slashes
    return api.get(`/content/kvn/by-path/${cleanPath}`);
  },
  getKvnChildren: (parentSlug) => api.get(`/content/kvn/${parentSlug}/children`),
  getKvnSeasonsNav: (parentSlug) => api.get(`/content/kvn/${parentSlug}/seasons-nav`),
  getKvnJuryStats: (params) => api.get('/content/kvn/jury-stats', { params }),
  
  // Cities (Geography)
  getCities: (params) => api.get('/cities/', { params }),
  getCity: (slug) => api.get(`/cities/${slug}`),
  getCityRelatedPeople: (cityId, limit = 100) => api.get(`/cities/${cityId}/related-people`, { params: { limit } }),
  getCityRelatedTeams: (cityId, limit = 500) => api.get(`/cities/${cityId}/related-teams`, { params: { limit } }),
  
  // Search
  search: (query, params) => api.get('/content/search', { params: { q: query, ...params } }),
  searchAutocomplete: (query) => api.get('/content/search/autocomplete', { params: { q: query, limit: 5 } }),
  searchByTag: (tag, params) => api.get('/content/search/by-tag', { params: { ...params, tag } }),
  
  // Stats
  getStats: () => api.get('/stats'),

  // Рейтинг узнаёт анонимного посетителя по cookie, в том числе при cross-origin разработке.
  getRating: (entityType, entityId) => api.get(
    `/ratings/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`,
    { withCredentials: true }
  ),
  putRating: (entityType, entityId, score) => api.put(
    `/ratings/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`,
    { score },
    { withCredentials: true }
  ),

  // Public voting uses the same browser session on polls embedded in a page and on the homepage.
  getPoll: (id) => readPoll(`/polls/${encodeURIComponent(id)}`, standalonePollConfig),
  votePoll: (id, optionId) => api.post(`/polls/${encodeURIComponent(id)}/vote`, { option_id: optionId }, standalonePollConfig),
  cancelPollVote: (id) => api.delete(`/polls/${encodeURIComponent(id)}/vote`, standalonePollConfig),
  getHomePoll: () => readPoll('/polls/home', homePollConfig),
  voteHomePoll: (id, optionId) => api.post(`/polls/home/${encodeURIComponent(id)}/vote`, { option_id: optionId }, homePollConfig),
  cancelHomePollVote: (id) => api.delete(`/polls/home/${encodeURIComponent(id)}/vote`, homePollConfig),
};

export default publicApi;
