import axios from 'axios';
import { getApiBase } from '../../utils/apiBase';
import { prepareEditorialRequest } from '@/lib/editorialTextColor';

export const API_BASE = getApiBase();

console.log('[API] API_BASE:', API_BASE);

// Create axios instance
const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add auth token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('admin_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return prepareEditorialRequest(config);
});

// --- Token refresh logic ---
let refreshPromise = null;

/**
 * Attempt to refresh the token via /auth/refresh.
 * Returns new token on success, null on failure.
 */
async function tryRefreshToken() {
  const token = localStorage.getItem('admin_token');
  if (!token) return null;
  try {
    // Use raw axios (not the `api` instance) to avoid interceptor loops
    const resp = await axios.post(
      `${API_BASE}/auth/refresh`,
      null,
      { headers: { Authorization: `Bearer ${token}` } }
    );
    const { access_token, user } = resp.data;
    localStorage.setItem('admin_token', access_token);
    if (user) localStorage.setItem('admin_user', JSON.stringify(user));
    return access_token;
  } catch {
    return null;
  }
}

function handleRefreshFailure() {
  localStorage.removeItem('admin_token');
  localStorage.removeItem('admin_user');
  if (typeof window !== 'undefined') {
    const path = window.location?.pathname || '';
    const isAdminArea = path === '/admin' || path.startsWith('/admin/');
    const isLoginPage = path === '/admin/login';
    if (isAdminArea && !isLoginPage) {
      window.location.assign('/admin/login');
    }
  }
}

function startTokenRefresh() {
  refreshPromise = tryRefreshToken()
    .then((newToken) => {
      if (!newToken) handleRefreshFailure();
      return newToken;
    })
    .finally(() => { refreshPromise = null; });
  return refreshPromise;
}

// Handle auth errors — smart: retry with refresh, distinguish network from 401
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // No response at all → network error (server down, rebuild, timeout).
    // Do NOT touch tokens — the server is simply unreachable.
    if (!error.response) {
      return Promise.reject(error);
    }

    // Skip refresh for login and refresh endpoints themselves
    const url = originalRequest?.url || '';
    const isAuthEndpoint = url.includes('/auth/login') || url.includes('/auth/refresh');

    if (error.response.status === 401 && !isAuthEndpoint && originalRequest && !originalRequest._retry) {
      // Mark every original request before waiting, so a retry 401 cannot refresh again.
      originalRequest._retry = true;
      const sharedRefresh = refreshPromise || startTokenRefresh();
      const newToken = await sharedRefresh;
      if (newToken) {
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return api(originalRequest);
      }
      return Promise.reject(error);
    }

    return Promise.reject(error);
  }
);

export default api;

// Helper to extract error message from API response
export const getErrorMessage = (err, defaultMsg = 'Ошибка') => {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) {
    // Pydantic validation errors - extract messages
    return detail.map(e => e.msg || JSON.stringify(e)).join(', ');
  } else if (typeof detail === 'object' && detail !== null) {
    return detail.msg || JSON.stringify(detail);
  } else if (typeof detail === 'string') {
    return detail;
  }
  return err.message || defaultMsg;
};

// Auth API
export const authApi = {
  login: (data) => api.post('/auth/login', data),
  me: () => api.get('/auth/me'),
  refresh: () => api.post('/auth/refresh'),
};

// Content API
export const contentApi = {
  // People
  listPeople: (params) => api.get('/content/people', { params }),
  // raw: ссылки как в данных, без замены отсутствующих страниц текстом (иначе сохранение их потеряет)
  getPerson: (id) => api.get(`/content/people/${id}`, { params: { raw: true } }),
  searchPeople: (q, limit = 10) => api.get('/content/people/search', { params: { q, limit } }),
  searchContent: (query, types, limit = 10) => api.get('/content/content/search', { params: { query, types, limit } }),
  searchForLinks: (query, types, limit = 10) => api.get('/content/search-for-links', { params: { query, types, limit } }),
  resolveContentLink: (contentType, idOrSlug) => api.get(`/content/content/${contentType}/${idOrSlug}/resolve-link`),
  createPerson: (data) => api.post('/content/people', data),
  updatePerson: (id, data) => api.put(`/content/people/${id}`, data),
  deletePerson: (id) => api.delete(`/content/people/${id}`),

  // Teams
  listTeams: (params) => api.get('/content/teams', { params }),
  getTeam: (id) => api.get(`/content/teams/${id}`, { params: { raw: true } }),
  createTeam: (data) => api.post('/content/teams', data),
  updateTeam: (id, data) => api.put(`/content/teams/${id}`, data),
  deleteTeam: (id) => api.delete(`/content/teams/${id}`),
  teamsBulkCheck: (data) => api.post('/content/teams/bulk-check', data),
  teamsBulkCreate: (data) => api.post('/content/teams/bulk-create', data),

  // Shows
  listShows: (params) => api.get('/content/shows', { params }),
  listShowsHierarchy: () => api.get('/content/shows-hierarchy'),
  getShow: (id) => api.get(`/content/shows/${id}`, { params: { raw: true } }),
  createShow: (data) => api.post('/content/shows', data),
  updateShow: (id, data) => api.put(`/content/shows/${id}`, data),
  deleteShow: (id) => api.delete(`/content/shows/${id}`),
  
  // KVN
  listKvn: (params) => api.get('/content/kvn', { params }),
  listKvnHierarchy: () => api.get('/content/kvn-hierarchy'),
  getKvn: (id) => api.get(`/content/kvn/${id}`, { params: { raw: true } }),
  createKvn: (data) => api.post('/content/kvn', data),
  getSeasonByPage: (pageId) => api.get(`/competitions/seasons/by-page/${pageId}`),
  updateSeason: (id, data) => api.put(`/competitions/seasons/${id}`, data),
  retrySeasonProjection: (id, data) => api.post(`/competitions/seasons/${id}/projections/retry`, data),
  previewSeasonImport: (data) => api.post('/competitions/seasons/import/preview', data),
  importSeason: (data) => api.post('/competitions/seasons/import', data),
  updateKvn: (id, data) => api.put(`/content/kvn/${id}`, data),
  deleteKvn: (id) => api.delete(`/content/kvn/${id}`),
  getKvnJuryStats: (params) => api.get('/content/kvn/jury-stats', { params }),

  // Articles
  listArticles: (params) => api.get('/content/articles', { params }),
  getArticle: (id) => api.get(`/content/articles/${id}`, { params: { raw: true } }),
  createArticle: (data) => api.post('/content/articles', data),
  updateArticle: (id, data) => api.put(`/content/articles/${id}`, data),
  deleteArticle: (id) => api.delete(`/content/articles/${id}`),

  // News
  listNews: (params) => api.get('/content/news', { params }),
  getNews: (id) => api.get(`/content/news/${id}`, { params: { raw: true } }),
  createNews: (data) => api.post('/content/news', data),
  updateNews: (id, data) => api.put(`/content/news/${id}`, data),
  deleteNews: (id) => api.delete(`/content/news/${id}`),

  // Polls embedded as page modules
  listPolls: (params) => api.get('/polls', { params }),
  getPollForEdit: (id) => api.get(`/polls/${id}/edit`),
  createPoll: (data) => api.post('/polls', data),
  updatePoll: (id, data) => api.put(`/polls/${id}`, data),

  // Quizzes
  listQuizzes: (params) => api.get('/content/quizzes', { params }),
  getQuiz: (id) => api.get(`/content/quizzes/${id}`),
  createQuiz: (data) => api.post('/content/quizzes', data),
  updateQuiz: (id, data) => api.put(`/content/quizzes/${id}`, data),
  deleteQuiz: (id) => api.delete(`/content/quizzes/${id}`),

  // Wiki
  listWiki: (params) => api.get('/content/wiki', { params }),
  getWiki: (id) => api.get(`/content/wiki/${id}`),
  createWiki: (data) => api.post('/content/wiki', data),
  updateWiki: (id, data) => api.put(`/content/wiki/${id}`, data),
  deleteWiki: (id) => api.delete(`/content/wiki/${id}`),

  // Cities (Geography)
  listCities: (params) => api.get('/cities/', { params }),
  getCity: (id) => api.get(`/cities/${id}`, { params: { raw: true } }),
  createCity: (data) => api.post('/cities/', data),
  updateCity: (id, data) => api.put(`/cities/${id}`, data),
  deleteCity: (id) => api.delete(`/cities/${id}`),

  // Search
  search: (params) => api.get('/content/search', { params }),

  // Составы команд
  getTeamMembers: (idOrSlug) => api.get(`/competitions/teams/${idOrSlug}/members`),
  createMembership: (data) => api.post('/competitions/memberships', data),
  updateMembership: (id, data) => api.put(`/competitions/memberships/${id}`, data),
  deleteMembership: (id) => api.delete(`/competitions/memberships/${id}`),
  importTeamRoster: (teamIdOrSlug) => api.post('/competitions/memberships/import-rosters', null, { params: { team: teamIdOrSlug } }),
  listMembershipLinkReviews: (params) => api.get('/competitions/membership-links/review', { params }),
  listMembershipTagReviews: (params) => api.get('/competitions/membership-tags/review', { params }),
  reviewMembershipTag: (id, data) => api.patch(`/competitions/membership-tags/review/${id}`, data),
  reviewMembershipLink: (id, data) => api.patch(`/competitions/membership-links/review/${id}`, data),

  // Duplicate content
  duplicateContent: (contentType, id) => api.post(`/content/${contentType}/${id}/duplicate`),
};

// Stats API
export const statsApi = {
  getStats: () => api.get('/stats'),
  getRandom: (type) => api.get(`/random/${type}`),
};

export const relatedNewsSettingsApi = {
  get: () => api.get('/related-news/settings'),
  update: (data) => api.put('/related-news/settings', data),
};

export const recommendationSettingsApi = {
  get: () => api.get('/recommendations/settings'),
  update: (data) => api.put('/recommendations/settings', data),
    searchPages: (params) => api.get('/recommendations/pages', { params }),
};

// Users API
export const usersApi = {
  list: (params) => api.get('/users', { params }),
  get: (id) => api.get(`/users/${id}`),
  update: (id, data) => api.put(`/users/${id}`, data),
  ban: (id) => api.post(`/users/${id}/ban`),
  unban: (id) => api.post(`/users/${id}/unban`),
  delete: (id) => api.delete(`/users/${id}`),
};

// Tags API
export const tagsApi = {
  list: (params) => api.get('/tags', { params }),
  getPopular: (limit) => api.get('/tags/popular', { params: { limit } }),
  create: (data) => api.post('/tags', data),
  update: (id, data) => api.put(`/tags/${id}`, data),
  delete: (id) => api.delete(`/tags/${id}`),
};

export const correctionSuggestionsApi = {
  list: (params) => api.get('/correction-suggestions', { params }),
  review: (id, data) => api.patch(`/correction-suggestions/${id}`, data),
  markRetentionChecked: (id) => api.patch(`/correction-suggestions/${id}/retention-check`),
};

export const homepageApi = {
  get: () => api.get('/homepage/settings'),
  save: data => api.put('/homepage/settings', data),
  options: (kind, q) => api.get('/homepage/options', { params: { kind, q } }),
  updates: status => api.get('/homepage/updates', { params: { status } }),
  updateOptions: (kind, q) => api.get('/homepage/updates/options', { params: { kind, q } }),
  addUpdate: data => api.post('/homepage/updates/manual', data),
  decideUpdate: (id, data) => api.post(`/homepage/updates/${id}/decision`, data),
};

export const editorialProposalsApi = {
  list: (params) => api.get('/editorial-proposals', { params }),
  create: (data) => api.post('/editorial-proposals', data),
  decide: (id, data) => api.post(`/editorial-proposals/${id}/decide`, data),
};

export const editorialImportsApi = {
  telegramStatus: () => api.get('/editorial-imports/telegram/status'),
  telegramPair: () => api.post('/editorial-imports/telegram/pairing'),
  claim: (id, data) => api.post(`/editorial-imports/${id}/claim`, data),
  release: (id, data) => api.post(`/editorial-imports/${id}/release`, data),
  touch: (id, data) => api.post(`/editorial-imports/${id}/touch`, data),
  list: (params) => api.get('/editorial-imports', { params }),
  importUrls: (urls) => api.post('/editorial-imports/import', { urls }),
  scan: (data = { days: 3, limit: 100 }) => api.post('/editorial-imports/scan', data),
  getSettings: (sourceId = '24smi') => api.get('/editorial-imports/settings', { params: { source_id: sourceId } }),
  updateSettings: (data) => api.put('/editorial-imports/settings', data),
  update: (id, data) => api.patch(`/editorial-imports/${id}`, data),
  approve: (id, data) => api.post(`/editorial-imports/${id}/approve`, data),
  reject: (id, data) => api.post(`/editorial-imports/${id}/reject`, data),
};

// Local page builder and reviewed page-package import.
export const pageBuilderApi = {
  capabilities: () => api.get('/page-packages/capabilities'),
  listDrafts: () => api.get('/page-builder/drafts'),
  createDraft: (data) => api.post('/page-builder/drafts', data),
  getDraft: (id) => api.get(`/page-builder/drafts/${id}`),
  updateDraft: (id, data) => api.put(`/page-builder/drafts/${id}`, data),
  uploadAsset: (id, file) => {
    const form = new FormData();
    form.append('file', file);
    return api.post(`/page-builder/drafts/${id}/assets`, form, { headers: { 'Content-Type': 'multipart/form-data' } });
  },
  getAsset: (id, assetId) => api.get(`/page-builder/drafts/${id}/assets/${assetId}`, { responseType: 'blob' }),
  generate: (id, data) => api.post(`/page-builder/drafts/${id}/generate`, data),
  cancel: (id) => api.post(`/page-builder/drafts/${id}/cancel`),
  acceptVersion: (id, data) => api.post(`/page-builder/drafts/${id}/accept`, data),
  exportDraft: (id, reviewed) => api.get(`/page-builder/drafts/${id}/export`, { params: { reviewed }, responseType: 'blob' }),
};

export const pagePackagesApi = {
  capabilities: () => api.get('/page-packages/capabilities'),
  preview: (file) => {
    const form = new FormData();
    form.append('file', file);
    return api.post('/page-packages/preview', form, { headers: { 'Content-Type': 'multipart/form-data' } });
  },
  getPreview: (id) => api.get(`/page-packages/${id}`),
  getAsset: (id, assetId) => api.get(`/page-packages/${id}/assets/${assetId}`, { responseType: 'blob' }),
  apply: (id, data) => api.post(`/page-packages/${id}/apply`, data),
};

// Media API
export const mediaApi = {
  uploadToSource: async (file, source, prefix = '') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('source', source);
    if (prefix) {
      formData.append('prefix', prefix);
    }
    return api.post('/media/upload-to-source', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
  },
  list: (params) => api.get('/media', { params }),
  get: (id) => api.get(`/media/${id}`),
  browse: (params) => api.get('/media/browse', { params }),
  upload: (file, metadata) => {
    const formData = new FormData();
    formData.append('file', file);
    if (metadata?.alt) formData.append('alt', metadata.alt);
    if (metadata?.caption) formData.append('caption', metadata.caption);
    return api.post('/media/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  update: (id, data) => api.put(`/media/${id}`, data),
  delete: (id) => api.delete(`/media/${id}`),
  deleteFromSource: (source, path) => api.delete('/media/source/delete', { params: { source, path } }),
  renameInSource: (source, path, newName) => api.put('/media/source/rename', null, { params: { source, path, new_name: newName } }),
};

// Templates API
export const templatesApi = {
  list: (params) => api.get('/templates', { params }),
  get: (id) => api.get(`/templates/${id}`),
  getDefault: (contentType) => api.get(`/templates/default/${contentType}`),
  create: (data) => api.post('/templates', data),
  update: (id, data) => api.put(`/templates/${id}`, data),
  setDefault: (id) => api.post(`/templates/${id}/set-default`),
  delete: (id) => api.delete(`/templates/${id}`),
  getModuleTypes: () => api.get('/templates/modules/types'),
  applyToTeams: (id, data) => api.post(`/templates/${id}/apply-to-teams`, data),
};

// Sections API
export const sectionsApi = {
  list: (params) => api.get('/sections', { params }),
  getTree: (params) => api.get('/sections/tree', { params }),
  getSection: (id) => api.get(`/sections/${id}`),
  getByPath: (path) => api.get(`/sections/path/${path}`),
  getChildren: (id, params) => api.get(`/sections/${id}/children`, { params }),
  createSection: (data) => api.post('/sections', data),
  updateSection: (id, data) => api.put(`/sections/${id}`, data),
  deleteSection: (id, cascade = false) => api.delete(`/sections/${id}`, { params: { cascade } }),
};
