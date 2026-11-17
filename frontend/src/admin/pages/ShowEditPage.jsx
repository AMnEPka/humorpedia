import { useState, useEffect } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { contentApi, getErrorMessage } from '../utils/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Save, ArrowLeft, Loader2, Plus, X, ExternalLink } from 'lucide-react';
import ModuleEditor from '../components/ModuleEditor';
import TagSelector from '../components/TagSelector';
import PersonSelector from '../components/PersonSelector';
import MediaSelector from '../components/MediaSelector';
import FactsEditor from '../components/FactsEditor';
import ContentRelationSelector from '../components/ContentRelationSelector';

const emptyShow = {
  title: '', slug: '', name: '', status: 'draft',
  aliases: [],
  poster: null, description: '',
  parent_id: null,
  facts: {},  // Произвольные факты key-value
  facts_order: [],  // Порядок фактов
  social_links: {},  // Социальные ссылки
  order: 0,  // Порядок среди соседних страниц (сезонов)
  modules: [], tags: [], related_person_ids: [],
  seo: { meta_title: '', meta_description: '' }
};

export default function ShowEditPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialParent = searchParams.get('parent');
  const isNew = id === 'new';

  const [show, setShow] = useState(emptyShow);
  const [aliasesText, setAliasesText] = useState('');
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [newFactKey, setNewFactKey] = useState('');
  const [newFactValue, setNewFactValue] = useState('');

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
      contentApi.getShow(id).then(res => {
        // Преобразуем poster из строки в объект MediaFile, если нужно
        let poster = res.data.poster;
        if (poster) {
          if (typeof poster === 'string') {
            poster = {
              url: poster,
              alt: '',
              caption: '',
              thumbnail: poster
            };
          }
          // Если poster уже объект, оставляем как есть
        } else {
          // Если постера нет, устанавливаем случайный паттерн
          poster = getRandomPattern();
        }
        
        setShow({ 
          ...emptyShow, 
          ...res.data, 
          poster: poster,
          facts: res.data.facts || {},
          social_links: res.data.social_links || {},
          seo: { ...emptyShow.seo, ...res.data.seo } 
        });
        setAliasesText((res.data.aliases || []).join('\n'));
      }).catch(() => setError('Ошибка загрузки')).finally(() => setLoading(false));
    } else {
      // Для новой страницы устанавливаем случайный паттерн
      setShow({
        ...emptyShow,
        parent_id: initialParent,
        poster: getRandomPattern()
      });
    }
  }, [id, isNew, initialParent]);

  const addSeasonModules = () => {
    const titles = ['Участники', '1/4 финала', 'Финал'];
    setShow(current => {
      const additional = titles.filter(title => !current.modules.some(module => (module.data?.title || module.title) === title));
      return { ...current, modules: [...current.modules, ...additional.map((title, index) => ({
        id: crypto.randomUUID(), type: 'text_block', visible: true, order: current.modules.length + index,
        data: { title, content: '' },
      }))] };
    });
  };

  const generateSlug = (t) => t.toLowerCase().replace(/[а-яё]/g, c => ({ 'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'yo','ж':'zh','з':'z','и':'i','й':'y','к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r','с':'s','т':'t','у':'u','ф':'f','х':'kh','ц':'ts','ч':'ch','ш':'sh','щ':'shch','ы':'y','э':'e','ю':'yu','я':'ya' }[c] || '')).replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

  const handleSave = async () => {
    setError(''); setSuccess(''); setSaving(true);
    try {
      // Prepare data for API - only send fields that are set and valid
      const dataToSend = {};
      
      // Always send these fields if they exist (even if empty for updates)
      if (show.title !== undefined) dataToSend.title = show.title;
      if (show.slug !== undefined) dataToSend.slug = show.slug;
      if (show.name !== undefined) dataToSend.name = show.name || ''; // Allow empty name
      dataToSend.aliases = [...new Set(aliasesText.split('\n').map(alias => alias.trim()).filter(Boolean))];
      // Handle poster - convert string to MediaFile object if needed
      if (show.poster) {
        if (typeof show.poster === 'string') {
          // Convert string URL to MediaFile object
          dataToSend.poster = {
            url: show.poster,
            alt: '',
            caption: '',
            thumbnail: show.poster
          };
        } else if (show.poster.url) {
          // Already a MediaFile object
          dataToSend.poster = show.poster;
        }
      } else if (show.poster === null) {
        // Explicitly set to null to clear poster
        dataToSend.poster = null;
      }
      dataToSend.facts = show.facts || {};
      dataToSend.facts_order = (show.facts_order || []).filter((k) => k in dataToSend.facts)
        .concat(Object.keys(dataToSend.facts).filter((k) => !(show.facts_order || []).includes(k)));
      dataToSend.social_links = show.social_links || {};
      dataToSend.order = Number(show.order) || 0;
      if (show.description) dataToSend.description = show.description;
      if (show.parent_id) dataToSend.parent_id = show.parent_id;
      if (show.modules) dataToSend.modules = show.modules;
      if (show.tags) dataToSend.tags = show.tags;
      if (show.seo) dataToSend.seo = show.seo;
      if (show.status) dataToSend.status = show.status;
      if (show.participant_ids) dataToSend.participant_ids = show.participant_ids;
      if (show.team_ids) dataToSend.team_ids = show.team_ids;
      // Always send related_person_ids, even if empty array
      if (show.related_person_ids !== undefined) {
        dataToSend.related_person_ids = Array.isArray(show.related_person_ids) ? show.related_person_ids : [];
      }
      
      console.log('Sending data:', JSON.stringify(dataToSend, null, 2));
      
      if (isNew) {
        const res = await contentApi.createShow(dataToSend);
        setSuccess('Создано!');
        navigate(`/admin/shows/${res.data.id}`, { replace: true });
      } else {
        await contentApi.updateShow(id, dataToSend);
        setSuccess('Сохранено!');
      }
    } catch (err) {
      console.error('Save error:', err);
      console.error('Error response:', err.response?.data);
      setError(getErrorMessage(err, 'Ошибка сохранения'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Button variant="ghost" size="icon" onClick={() => navigate('/admin/shows')}><ArrowLeft className="h-5 w-5" /></Button>
          <div>
            <h1 className="text-2xl font-bold">{isNew ? 'Новое шоу' : show.name || 'Редактирование'}</h1>
            {!isNew && <p className="text-sm text-muted-foreground">/{show.slug}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {!isNew && show.slug && (
            <Button variant="outline" onClick={() => window.open(`/shows/${show.full_path || show.slug}`, '_blank')}>
              <ExternalLink className="mr-2 h-4 w-4" />Предпросмотр
            </Button>
          )}
          <Select value={show.status} onValueChange={(v) => setShow(p => ({ ...p, status: v }))}>
            <SelectTrigger className="w-[150px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="draft">Черновик</SelectItem>
              <SelectItem value="published">Опубликовать</SelectItem>
              <SelectItem value="archived">В архив</SelectItem>
            </SelectContent>
          </Select>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />} Сохранить
          </Button>
        </div>
      </div>

      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      {success && <Alert><AlertDescription>{success}</AlertDescription></Alert>}

      <Tabs defaultValue="main" className="space-y-6">
        <TabsList>
          <TabsTrigger value="main">Основное</TabsTrigger>
          <TabsTrigger value="facts">Факты</TabsTrigger>
          <TabsTrigger value="modules">Модули ({show.modules.length})</TabsTrigger>
          <TabsTrigger value="seo">SEO</TabsTrigger>
        </TabsList>

        <TabsContent value="main" className="space-y-6">
          <div className="grid md:grid-cols-2 gap-6">
            <Card>
              <CardHeader><CardTitle>Основная информация</CardTitle></CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="show-name">Название шоу</Label>
                  <Input id="show-name" value={show.name} onChange={(e) => setShow(p => ({ ...p, name: e.target.value, title: p.title || e.target.value, slug: p.slug || generateSlug(e.target.value) }))} placeholder="Comedy Club" />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="show-title">Заголовок страницы</Label>
                  <Input id="show-title" value={show.title} onChange={(e) => setShow(p => ({ ...p, title: e.target.value }))} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="show-aliases">Алиасы для поиска</Label>
                  <Textarea id="show-aliases" value={aliasesText} onChange={(e) => setAliasesText(e.target.value)} rows={3} placeholder="Каждый вариант названия с новой строки" />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="show-slug">URL (slug)</Label>
                  <Input id="show-slug" value={show.slug} onChange={(e) => setShow(p => ({ ...p, slug: e.target.value }))} />
                  {show.full_path && (
                    <p className="text-xs text-muted-foreground">Адрес: /shows/{show.full_path}</p>
                  )}
                </div>
                {isNew && <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">Родительское шоу</legend>
                  <ContentRelationSelector type="show" single value={show.parent_id ? [show.parent_id] : []}
                    onChange={([parent_id]) => setShow(p => ({ ...p, parent_id: parent_id || null }))} />
                  <p className="text-sm text-muted-foreground">Для сезона выберите его шоу и укажите адрес вида season2.</p>
                </fieldset>}
                {show.parent_id && (
                  <div className="space-y-2">
                    <Label>Порядок среди разделов родительского шоу</Label>
                    <Input type="number" value={show.order ?? 0} onChange={(e) => setShow(p => ({ ...p, order: e.target.value }))} />
                  </div>
                )}
                <div className="space-y-2">
                  <Label>Описание</Label>
                  <Textarea value={show.description || ''} onChange={(e) => setShow(p => ({ ...p, description: e.target.value }))} rows={4} />
                </div>
                <MediaSelector
                  value={show.poster}
                  onChange={(poster) => setShow(p => ({ ...p, poster }))}
                  label="Постер шоу"
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Теги</CardTitle></CardHeader>
              <CardContent>
                <TagSelector value={show.tags} onChange={(tags) => setShow(p => ({ ...p, tags }))} placeholder="Выберите или добавьте тег..." />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Связанные люди</CardTitle></CardHeader>
              <CardContent>
                <PersonSelector value={show.related_person_ids || []} onChange={(ids) => setShow(p => ({ ...p, related_person_ids: ids }))} placeholder="Выберите людей..." />
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="facts" className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Факты о шоу</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              {/* Существующие факты (порядок — перетаскиванием) */}
              {Object.keys(show.facts || {}).length > 0 ? (
                <FactsEditor
                  facts={show.facts || {}}
                  factsOrder={show.facts_order || []}
                  onChange={({ facts, facts_order }) => setShow(p => ({ ...p, facts, facts_order }))}
                />
              ) : (
                <p className="text-muted-foreground text-sm">Нет фактов</p>
              )}
              
              {/* Добавить новый факт */}
              <div className="flex items-center gap-2 pt-4 border-t">
                <Input 
                  value={newFactKey} 
                  onChange={(e) => setNewFactKey(e.target.value)}
                  placeholder="Название (напр. Статус шоу)"
                  className="w-1/3"
                />
                <Input 
                  value={newFactValue} 
                  onChange={(e) => setNewFactValue(e.target.value)}
                  placeholder="Значение"
                  className="flex-1"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && newFactKey.trim() && newFactValue.trim()) {
                      setShow(p => ({ ...p, facts: { ...p.facts, [newFactKey.trim()]: newFactValue.trim() }, facts_order: [...(p.facts_order || []), newFactKey.trim()] }));
                      setNewFactKey('');
                      setNewFactValue('');
                    }
                  }}
                />
                <Button 
                  variant="outline"
                  onClick={() => {
                    if (newFactKey.trim() && newFactValue.trim()) {
                      setShow(p => ({ ...p, facts: { ...p.facts, [newFactKey.trim()]: newFactValue.trim() }, facts_order: [...(p.facts_order || []), newFactKey.trim()] }));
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

          <Card>
            <CardHeader><CardTitle>Ссылки</CardTitle></CardHeader>
            <CardContent>
              <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
                {['website', 'vk', 'telegram', 'youtube', 'instagram'].map(key => (
                  <div key={key} className="space-y-2">
                    <Label>{key === 'website' ? 'Официальный сайт' : key === 'vk' ? 'ВКонтакте' : key.charAt(0).toUpperCase() + key.slice(1)}</Label>
                    <Input 
                      value={show.social_links?.[key] || ''} 
                      onChange={(e) => setShow(p => ({ ...p, social_links: { ...p.social_links, [key]: e.target.value } }))}
                      placeholder="https://..."
                    />
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="modules" className="space-y-3">
          {show.parent_id && <div className="space-y-2">
            <Button type="button" variant="outline" onClick={addSeasonModules}>Добавить структуру сезона</Button>
            <p className="text-sm text-muted-foreground">Заполните этапы текстом и таблицами. В финальной таблице назовите столбцы «Команда» и «Итого», чтобы сайт показал лидера сезона.</p>
          </div>}
          <ModuleEditor modules={show.modules} onChange={(m) => setShow(p => ({ ...p, modules: m }))} contentType="show" />
        </TabsContent>

        <TabsContent value="seo">
          <Card>
            <CardHeader><CardTitle>SEO настройки</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2"><Label>Meta Title</Label><Input value={show.seo.meta_title || ''} onChange={(e) => setShow(p => ({ ...p, seo: { ...p.seo, meta_title: e.target.value } }))} /></div>
              <div className="space-y-2"><Label>Meta Description</Label><Textarea value={show.seo.meta_description || ''} onChange={(e) => setShow(p => ({ ...p, seo: { ...p.seo, meta_description: e.target.value } }))} rows={3} /></div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
