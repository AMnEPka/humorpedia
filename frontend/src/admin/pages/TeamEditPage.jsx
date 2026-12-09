import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { contentApi, templatesApi } from '../utils/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import {
  Select, SelectContent, SelectItem, 
  SelectTrigger, SelectValue
} from '@/components/ui/select';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Save, ArrowLeft, Loader2, Plus, X, ExternalLink } from 'lucide-react';
import ModuleEditor from '../components/ModuleEditor';
import TagSelector from '../components/TagSelector';
import MediaSelector from '../components/MediaSelector';
import AdditionalPhotosEditor from '../components/AdditionalPhotosEditor';
import FactsEditor from '../components/FactsEditor';
import TeamMembershipsEditor from '../components/TeamMembershipsEditor';
import RelatedTeamsEditor from '../components/RelatedTeamsEditor';
import { teamUrl } from '@/utils/teams';

const emptyTeam = {
  title: '',
  slug: '',
  name: '',
  team_type: 'kvn',
  show_id: null,  // команда шоу (_id корневого шоу); пусто — команда КВН
  related_team_ids: [],  // та же команда в других шоу (связь двусторонняя)
  related_teams: [],     // карточки для показа (от API, не сохраняются)
  status: 'draft',
  logo: null,
  additional_photos: [],
  facts: {},  // Гибкая таблица фактов (ключ-значение)
  facts_order: [],
  aliases: [],  // Алиасы названий команды (например, "Пермский край" для "Сборная Пермского края")
  primary_tag: null,  // Базовый тег команды
  social_links: {
    vk: '',
    telegram: '',
    youtube: '',
    instagram: '',
    website: ''
  },
  modules: [],
  tags: [],
  seo: {
    meta_title: '',
    meta_description: '',
    keywords: []
  }
};

export default function TeamEditPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const isNew = id === 'new';

  const [team, setTeam] = useState(emptyTeam);
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [newFactKey, setNewFactKey] = useState('');
  const [newFactValue, setNewFactValue] = useState('');
  const [teamTemplates, setTeamTemplates] = useState([]);
  const [templatesLoading, setTemplatesLoading] = useState(false);
  const [selectedTemplateId, setSelectedTemplateId] = useState('');
  const [shows, setShows] = useState([]);

  // Шоу для привязки команды (корневые)
  useEffect(() => {
    contentApi.listShowsHierarchy()
      .then(res => setShows(res.data?.items || []))
      .catch(() => setShows([]));
  }, []);

  // Функция для получения случайного паттерна
  const getRandomPattern = () => {
    const patterns = [
      '/media/imported/images/pattern/1.jpg',
      '/media/imported/images/pattern/2.jpg',
      '/media/imported/images/pattern/3.jpg',
      '/media/imported/images/pattern/4.jpg'
    ];
    const randomIndex = Math.floor(Math.random() * patterns.length);
    return {
      url: patterns[randomIndex],
      alt: '',
      caption: '',
      thumbnail: patterns[randomIndex]
    };
  };

  useEffect(() => {
    if (!isNew) {
      const fetchTeam = async () => {
        try {
          const response = await contentApi.getTeam(id);
          // Преобразуем logo из строки в объект MediaFile, если нужно
          // Также проверяем альтернативные поля: image, cover_image, poster
          let logo = response.data.logo || response.data.image || response.data.cover_image?.url || response.data.cover_image || response.data.poster;
          
          // Проверяем, есть ли реальный логотип
          const hasValidLogo = logo && (
            (typeof logo === 'string' && logo.trim() !== '') ||
            (typeof logo === 'object' && logo !== null && 
             ((logo.url && logo.url.trim() !== '') || (logo.thumbnail && logo.thumbnail.trim() !== '')))
          );
          
          if (hasValidLogo) {
            if (typeof logo === 'string') {
              // Добавляем / в начало если путь не абсолютный
              const logoUrl = logo.startsWith('/') || logo.startsWith('http') ? logo : `/${logo}`;
              logo = {
                url: logoUrl,
                alt: '',
                caption: '',
                thumbnail: logoUrl
              };
            } else if (typeof logo === 'object' && logo !== null) {
              // Если logo уже объект, нормализуем структуру
              let logoUrl = (logo.url && logo.url.trim() !== '') ? logo.url : 
                            (logo.thumbnail && logo.thumbnail.trim() !== '') ? logo.thumbnail : '';
              // Добавляем / в начало если путь не абсолютный
              if (logoUrl && !logoUrl.startsWith('/') && !logoUrl.startsWith('http')) {
                logoUrl = `/${logoUrl}`;
              }
              let logoThumbnail = (logo.thumbnail && logo.thumbnail.trim() !== '') ? logo.thumbnail : 
                                  (logo.url && logo.url.trim() !== '') ? logo.url : '';
              if (logoThumbnail && !logoThumbnail.startsWith('/') && !logoThumbnail.startsWith('http')) {
                logoThumbnail = `/${logoThumbnail}`;
              }
              
              // Если есть хотя бы один валидный URL, создаём нормализованный объект
              if (logoUrl) {
                logo = {
                  url: logoUrl,
                  alt: logo.alt || '',
                  caption: logo.caption || '',
                  thumbnail: logoThumbnail
                };
              } else {
                // Если нет валидного URL, считаем что логотипа нет
                logo = getRandomPattern();
              }
            }
          } else {
            // Если логотипа нет или пустой, устанавливаем случайный паттерн
            logo = getRandomPattern();
          }
          
          // Загружаем все факты - фильтруем только валидные строковые значения
          const loadedFacts = response.data.facts || {};
          const validFacts = {};
          Object.entries(loadedFacts).forEach(([key, value]) => {
            // Принимаем только строки, числа и булевы значения
            if (typeof value === 'string') {
              validFacts[key] = value;
            } else if (typeof value === 'number') {
              validFacts[key] = String(value);
            } else if (typeof value === 'boolean') {
              validFacts[key] = value ? 'Да' : 'Нет';
            }
            // Игнорируем объекты, массивы и другие типы (включая объекты ошибок валидации)
          });
          
          // Устанавливаем primary_tag по умолчанию, если он не задан
          const primaryTag = response.data.primary_tag || response.data.name || response.data.title || null;
          
          setTeam({
            ...emptyTeam,
            ...response.data,
            logo: logo,
            additional_photos: response.data.additional_photos ?? [],
            facts: validFacts,
            facts_order: response.data.facts_order || [],
            primary_tag: primaryTag,
            social_links: { ...emptyTeam.social_links, ...response.data.social_links },
            seo: { ...emptyTeam.seo, ...response.data.seo }
          });
        } catch (err) {
          setError('Ошибка загрузки данных');
        } finally {
          setLoading(false);
        }
      };
      fetchTeam();
    } else {
      // Для новой страницы устанавливаем случайный паттерн
      setTeam({
        ...emptyTeam,
        logo: getRandomPattern()
      });
    }
  }, [id, isNew]);

  // For new teams: allow selecting a template and auto-fill modules.
  useEffect(() => {
    if (!isNew) return;
    let cancelled = false;

    const fetchTemplates = async () => {
      setTemplatesLoading(true);
      try {
        const res = await templatesApi.list({ content_type: 'team', limit: 200 });
        const items = res.data?.items || [];
        if (cancelled) return;
        setTeamTemplates(items);

        // Auto-select default team template (if any) and prefill modules.
        const def = items.find(t => t.is_default);
        if (def?._id) {
          setSelectedTemplateId(def._id);
          setTeam(prev => ({ ...prev, modules: Array.isArray(def.modules) ? def.modules : [] }));
        }
      } catch (e) {
        // ignore
      } finally {
        if (!cancelled) setTemplatesLoading(false);
      }
    };

    fetchTemplates();
    return () => { cancelled = true; };
  }, [isNew]);

  const handleTemplateSelect = async (templateId) => {
    setSelectedTemplateId(templateId);
    if (!templateId) return;
    if (templateId === 'none') {
      setTeam(prev => ({ ...prev, modules: [] }));
      return;
    }

    setTemplatesLoading(true);
    try {
      const res = await templatesApi.get(templateId);
      const modules = res.data?.modules;
      setTeam(prev => ({ ...prev, modules: Array.isArray(modules) ? modules : [] }));
      setSuccess('Шаблон применён: вкладка "Модули" обновлена');
    } catch (err) {
      setError(err.response?.data?.detail || 'Ошибка загрузки шаблона');
    } finally {
      setTemplatesLoading(false);
    }
  };

  const generateSlug = (title) => {
    const translitMap = {
      'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
      'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
      'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
      'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
      'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya'
    };
    return title.toLowerCase()
      .split('')
      .map(char => translitMap[char] || char)
      .join('')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '');
  };

  const handleNameChange = (e) => {
    const name = e.target.value;
    setTeam(prev => ({
      ...prev,
      name,
      title: prev.title || name,
      slug: prev.slug || generateSlug(name),
      // Устанавливаем primary_tag по умолчанию, если он не задан
      primary_tag: prev.primary_tag === null || prev.primary_tag === undefined ? name : prev.primary_tag
    }));
  };

  const handleSave = async () => {
    setError('');
    setSuccess('');
    setSaving(true);

    try {
      // Фильтруем facts: оставляем только валидные строковые значения
      // Это защищает от объектов ошибок валидации
      // ВАЖНО: Все значения должны быть строками для валидации Dict[str, str]
      const validFacts = Object.entries(team.facts || {}).reduce((acc, [key, value]) => {
        if (value === null || value === undefined) return acc;
        if (typeof value === 'string') {
          acc[key] = value;
        } else if (typeof value === 'number') {
          acc[key] = String(value);
        } else if (typeof value === 'boolean') {
          acc[key] = value ? 'Да' : 'Нет';
        }
        // Игнорируем объекты, массивы и другие типы
        return acc;
      }, {});
      
      // Устанавливаем primary_tag по умолчанию, если он не задан
      const primaryTag = team.primary_tag || team.name || team.title || null;
      
      const teamToSave = {
        ...team,
        facts: validFacts,
        primary_tag: primaryTag,
        // "" — перевести в команды КВН (адрес и тип вычисляет сервер)
        show_id: team.show_id || '',
      };
      delete teamToSave.show;
      delete teamToSave.url;
      delete teamToSave.full_path;
      delete teamToSave.related_teams;
      if (team.show_id) delete teamToSave.additional_photos;

      // facts_order: фильтруем и дополняем по текущим ключам
      const keys = Object.keys(validFacts);
      const order = Array.isArray(team.facts_order) ? team.facts_order : [];
      const filtered = order.filter((k) => keys.includes(k));
      const rest = keys.filter((k) => !filtered.includes(k));
      teamToSave.facts_order = [...filtered, ...rest];
      
      if (isNew) {
        const response = await contentApi.createTeam(teamToSave);
        setSuccess('Создано!');
        navigate(`/admin/teams/${response.data.id}`, { replace: true });
      } else {
        await contentApi.updateTeam(id, teamToSave);
        const fresh = await contentApi.getTeam(id);
        setTeam(prev => ({ ...prev, full_path: fresh.data.full_path, team_type: fresh.data.team_type, url: fresh.data.url }));
        setSuccess('Сохранено!');
      }
      } catch (err) {
        // Обрабатываем ошибки валидации (422) - конвертируем в строку
        let errorMessage = 'Ошибка сохранения';
        if (err.response?.data?.detail) {
          const detail = err.response.data.detail;
          if (typeof detail === 'string') {
            errorMessage = detail;
          } else if (Array.isArray(detail)) {
            // Если это массив ошибок валидации, объединяем их в строку
            errorMessage = detail.map((e) => {
              if (typeof e === 'string') return e;
              if (typeof e === 'object' && e.msg) return e.msg;
              return JSON.stringify(e);
            }).join(', ');
          } else if (typeof detail === 'object') {
            // Если это объект ошибки, пытаемся извлечь сообщение
            errorMessage = detail.msg || detail.message || JSON.stringify(detail);
          }
        }
        setError(errorMessage);
      } finally {
        setSaving(false);
      }
  };


  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Button variant="ghost" size="icon" onClick={() => navigate('/admin/teams')}>
            <ArrowLeft className="h-5 w-5" />
          </Button>
          <div>
            <h1 className="text-2xl font-bold">
              {isNew ? 'Новая команда' : team.name || 'Редактирование'}
            </h1>
            {!isNew && <p className="text-sm text-muted-foreground">{teamUrl(team)}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {!isNew && team.slug && (
            <Button 
              variant="outline" 
              onClick={() => window.open(teamUrl(team), '_blank')}
            >
              <ExternalLink className="mr-2 h-4 w-4" />
              Предпросмотр
            </Button>
          )}
          <Select 
            value={team.status} 
            onValueChange={(v) => setTeam(prev => ({ ...prev, status: v }))}
          >
            <SelectTrigger className="w-[150px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="draft">Черновик</SelectItem>
              <SelectItem value="published">Опубликовать</SelectItem>
              <SelectItem value="archived">В архив</SelectItem>
            </SelectContent>
          </Select>
          <Button onClick={handleSave} disabled={saving} data-testid="save-btn">
            {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
            Сохранить
          </Button>
        </div>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>
            {typeof error === 'string' ? error : JSON.stringify(error)}
          </AlertDescription>
        </Alert>
      )}
      {success && (
        <Alert>
          <AlertDescription>
            {typeof success === 'string' ? success : JSON.stringify(success)}
          </AlertDescription>
        </Alert>
      )}

      <Tabs defaultValue="main" className="space-y-6">
        <TabsList>
          <TabsTrigger value="main">Основное</TabsTrigger>
          <TabsTrigger value="facts">Факты</TabsTrigger>
          <TabsTrigger value="modules">Модули ({team.modules.length})</TabsTrigger>
          {!isNew && <TabsTrigger value="members">Состав</TabsTrigger>}
          <TabsTrigger value="seo">SEO</TabsTrigger>
        </TabsList>

        {/* Main tab */}
        <TabsContent value="main" className="space-y-6">
          <div className="grid md:grid-cols-2 gap-6">
            <Card>
              <CardHeader>
                <CardTitle>Основная информация</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <Label>Название команды</Label>
                  <Input
                    value={team.name}
                    onChange={handleNameChange}
                    placeholder="Сборная Пятигорска"
                    data-testid="name-input"
                  />
                </div>
                <div className="space-y-2">
                  <Label>Заголовок страницы</Label>
                  <Input
                    value={team.title}
                    onChange={(e) => setTeam(prev => ({ ...prev, title: e.target.value }))}
                    placeholder="Сборная Пятигорска - команда КВН"
                  />
                </div>
                <div className="space-y-2">
                  <Label>URL (slug)</Label>
                  <Input
                    value={team.slug}
                    onChange={(e) => setTeam(prev => ({ ...prev, slug: e.target.value }))}
                    placeholder="sbornaya-pyatigorska"
                  />
                </div>
                <div className="space-y-2">
                  <Label>Шоу</Label>
                  <Select
                    value={team.show_id || 'kvn'}
                    onValueChange={(v) => setTeam(prev => ({ ...prev, show_id: v === 'kvn' ? null : v }))}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="kvn">КВН (команда КВН)</SelectItem>
                      {shows.map(show => (
                        <SelectItem key={show._id} value={show._id}>{show.title || show.name}</SelectItem>
                      ))}
                      {team.show_id && team.show && !shows.some(s => s._id === team.show_id) && (
                        <SelectItem value={team.show_id}>{team.show.title}</SelectItem>
                      )}
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-muted-foreground">
                    Команда КВН — /kvn/teams/{'{slug}'}; команда шоу — /shows/{'{шоу}'}/teams/{'{slug}'}, под названием подпись «Команда шоу «…»».
                    Одна и та же команда в разных шоу — разные страницы.
                  </p>
                </div>
                <div className="space-y-2">
                  <Label>Эта команда в КВН и других шоу</Label>
                  <RelatedTeamsEditor
                    teamId={isNew ? null : id}
                    ids={team.related_team_ids || []}
                    teams={team.related_teams || []}
                    onChange={(ids, teams) => setTeam(prev => ({ ...prev, related_team_ids: ids, related_teams: teams }))}
                  />
                </div>

                {isNew && (
                  <div className="space-y-2">
                    <Label>Шаблон модулей</Label>
                    <Select
                      value={selectedTemplateId || 'none'}
                      onValueChange={handleTemplateSelect}
                      disabled={templatesLoading}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder={templatesLoading ? 'Загрузка...' : 'Выберите шаблон'} />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="none">Без шаблона</SelectItem>
                        {teamTemplates.map(t => (
                          <SelectItem key={t._id} value={t._id}>
                            {t.name}{t.is_default ? ' (по умолчанию)' : ''}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-muted-foreground">
                      Выбор шаблона заполнит вкладку <b>Модули</b> готовым набором блоков.
                    </p>
                  </div>
                )}

                <MediaSelector
                  value={team.logo}
                  onChange={(logo) => setTeam(prev => ({ ...prev, logo }))}
                  label="Логотип команды"
                />
                {!team.show_id && (
                  <AdditionalPhotosEditor
                    value={team.additional_photos}
                    onChange={(additional_photos) => setTeam(prev => ({ ...prev, additional_photos }))}
                  />
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Теги</CardTitle>
                <CardDescription>
                  Базовый тег используется при автоматическом добавлении команды в сезоны КВН
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <Label>Базовый тег</Label>
                  <Input
                    value={team.primary_tag || ''}
                    onChange={(e) => setTeam(prev => ({ ...prev, primary_tag: e.target.value || null }))}
                    placeholder={team.name || 'Название команды'}
                  />
                  <p className="text-xs text-muted-foreground">
                    По умолчанию совпадает с названием команды. Можно изменить для использования другого тега в сезонах.
                  </p>
                </div>
                <div className="space-y-2">
                  <Label>Все теги</Label>
                  <TagSelector
                    value={team.tags}
                    onChange={(tags) => setTeam(prev => ({ ...prev, tags }))}
                    placeholder="Выберите или добавьте тег..."
                  />
                </div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Алиасы названий</CardTitle>
              <CardDescription>
                Альтернативные названия команды для сопоставления в сезонах КВН.
                Например, для команды "Сборная Пермского края" можно добавить алиас "Пермский край".
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                {team.aliases && team.aliases.length > 0 && (
                  <div className="space-y-2">
                    {team.aliases.map((alias, idx) => (
                      <div key={idx} className="flex items-center gap-2">
                        <Input
                          value={alias}
                          onChange={(e) => {
                            const newAliases = [...team.aliases];
                            newAliases[idx] = e.target.value;
                            setTeam(prev => ({ ...prev, aliases: newAliases }));
                          }}
                          placeholder="Альтернативное название"
                        />
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => {
                            const newAliases = team.aliases.filter((_, i) => i !== idx);
                            setTeam(prev => ({ ...prev, aliases: newAliases }));
                          }}
                        >
                          <X className="h-4 w-4" />
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setTeam(prev => ({
                      ...prev,
                      aliases: [...(prev.aliases || []), '']
                    }));
                  }}
                >
                  <Plus className="mr-2 h-4 w-4" />
                  Добавить алиас
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Социальные сети</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
                {Object.entries({ vk: 'ВКонтакте', telegram: 'Telegram', youtube: 'YouTube', instagram: 'Instagram', website: 'Сайт' }).map(([key, label]) => (
                  <div key={key} className="space-y-2">
                    <Label>{label}</Label>
                    <Input
                      value={team.social_links[key] || ''}
                      onChange={(e) => setTeam(prev => ({
                        ...prev,
                        social_links: { ...prev.social_links, [key]: e.target.value }
                      }))}
                      placeholder="https://..."
                    />
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Facts tab */}
        <TabsContent value="facts" className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Таблица фактов</CardTitle>
              <CardDescription>
                Дополнительные факты о команде, которые отображаются в модуле facts_table
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Существующие факты */}
              {Object.keys(team.facts || {}).length > 0 ? (
                <FactsEditor
                  facts={team.facts || {}}
                  factsOrder={team.facts_order || []}
                  onChange={({ facts, facts_order }) => setTeam(prev => ({ ...prev, facts, facts_order }))}
                />
              ) : <p className="text-muted-foreground text-sm">Нет дополнительных фактов</p>}
              
              {/* Добавить новый факт */}
              <div className="flex items-center gap-2 pt-4 border-t">
                <Input
                  value={newFactKey}
                  onChange={(e) => setNewFactKey(e.target.value)}
                  placeholder="Название (напр. Лига)"
                  className="w-1/3"
                />
                <Input
                  value={newFactValue}
                  onChange={(e) => setNewFactValue(e.target.value)}
                  placeholder="Значение"
                  className="flex-1"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && newFactKey.trim() && newFactValue.trim()) {
                      setTeam(prev => ({
                        ...prev,
                        facts: { ...prev.facts, [newFactKey.trim()]: newFactValue.trim() },
                        facts_order: [...(prev.facts_order || []), newFactKey.trim()]
                      }));
                      setNewFactKey('');
                      setNewFactValue('');
                    }
                  }}
                />
                <Button 
                  variant="outline"
                  onClick={() => {
                    if (newFactKey.trim() && newFactValue.trim()) {
                      setTeam(prev => ({
                        ...prev,
                        facts: { ...prev.facts, [newFactKey.trim()]: newFactValue.trim() },
                        facts_order: [...(prev.facts_order || []), newFactKey.trim()]
                      }));
                      setNewFactKey('');
                      setNewFactValue('');
                    }
                  }}
                >
                  <Plus className="h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Modules tab */}
        <TabsContent value="modules">
          <ModuleEditor
            modules={team.modules}
            onChange={(modules) => setTeam(prev => ({ ...prev, modules }))}
            contentType="team"
          />
        </TabsContent>

        {/* Состав команды */}
        {!isNew && (
          <TabsContent value="members">
            <TeamMembershipsEditor teamId={id} />
          </TabsContent>
        )}

        {/* SEO tab */}
        <TabsContent value="seo">
          <Card>
            <CardHeader>
              <CardTitle>SEO настройки</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Meta Title</Label>
                <Input
                  value={team.seo.meta_title || ''}
                  onChange={(e) => setTeam(prev => ({ ...prev, seo: { ...prev.seo, meta_title: e.target.value } }))}
                  placeholder="Заголовок для поисковиков"
                />
              </div>
              <div className="space-y-2">
                <Label>Meta Description</Label>
                <Input
                  value={team.seo.meta_description || ''}
                  onChange={(e) => setTeam(prev => ({ ...prev, seo: { ...prev.seo, meta_description: e.target.value } }))}
                  placeholder="Описание для поисковиков"
                />
              </div>
            </CardContent>
          </Card>
          <Card className="mt-4">
            <CardHeader><CardTitle>Старые URL (редиректы)</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">
                URL со старого сайта humorpedia.ru, с которых будет идти переадресация на текущую страницу.
              </p>
              {(team.old_urls || []).map((url, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <Input
                    value={url}
                    onChange={(e) => {
                      const newUrls = [...(team.old_urls || [])];
                      newUrls[idx] = e.target.value;
                      setTeam(p => ({ ...p, old_urls: newUrls }));
                    }}
                    placeholder="/kvn/team/negoden.html"
                    className="font-mono text-sm"
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => {
                      const newUrls = (team.old_urls || []).filter((_, i) => i !== idx);
                      setTeam(p => ({ ...p, old_urls: newUrls }));
                    }}
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              ))}
              <Button
                variant="outline"
                size="sm"
                onClick={() => setTeam(p => ({ ...p, old_urls: [...(p.old_urls || []), ''] }))}
              >
                <Plus className="h-4 w-4 mr-1" /> Добавить старый URL
              </Button>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
