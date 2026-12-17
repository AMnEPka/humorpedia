import { useState, useEffect, useRef } from 'react';
import { changedNewsFields, newsSourceError, publicNewsSources } from '../../utils/newsSources';
import { useParams, useNavigate } from 'react-router-dom';
import { contentApi, getErrorMessage } from '../utils/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Checkbox } from '@/components/ui/checkbox';
import { Save, ArrowLeft, Loader2, ExternalLink } from 'lucide-react';
import TagSelector from '../components/TagSelector';
import PersonSelector from '../components/PersonSelector';
import ModuleEditor from '../components/ModuleEditor';
import MediaSelector from '../components/MediaSelector';
import RelatedArticlesSelector from '../components/RelatedArticlesSelector';
import ContentRelationSelector from '../components/ContentRelationSelector';

const emptyNews = {
  title: '',
  slug: '',
  status: 'draft',
  excerpt: '',
  cover_image: null,
  important: false,
  sources: [],
  modules: [],
  tags: [],
  related_person_ids: [],
  related_team_ids: [],
  related_show_ids: [],
  related_article_ids: [],
  seo: { meta_title: '', meta_description: '' }
};

export default function NewsEditPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const isNew = id === 'new';

  const [news, setNews] = useState(emptyNews);
  const savedNews = useRef(null);
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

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
      contentApi.getNews(id)
        .then(res => {
          // Преобразуем cover_image из строки в объект MediaFile, если нужно
          let cover_image = res.data.cover_image;
          if (cover_image) {
            if (typeof cover_image === 'string') {
              cover_image = {
                url: cover_image,
                alt: '',
                caption: '',
                thumbnail: cover_image
              };
            }
            // Если cover_image уже объект, оставляем как есть
          } else {
            // Если обложки нет, устанавливаем случайный паттерн
            cover_image = getRandomPattern();
          }
          
          const editable = {
            ...emptyNews, 
            ...res.data, 
            cover_image: cover_image,
            sources: Array.isArray(res.data.sources) ? res.data.sources : [],
            seo: { ...emptyNews.seo, ...res.data.seo }
          };
          savedNews.current = editable;
          setNews(editable);
        })
        .catch(() => setError('Ошибка загрузки'))
        .finally(() => setLoading(false));
    } else {
      // Для новой страницы устанавливаем случайный паттерн
      setNews({
        ...emptyNews,
        cover_image: getRandomPattern()
      });
    }
  }, [id, isNew]);

  const generateSlug = (t) => t.toLowerCase()
    .replace(/[а-яё]/g, c => ({
      'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'yo','ж':'zh','з':'z',
      'и':'i','й':'y','к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r',
      'с':'s','т':'t','у':'u','ф':'f','х':'kh','ц':'ts','ч':'ch','ш':'sh',
      'щ':'shch','ы':'y','э':'e','ю':'yu','я':'ya'
    }[c] || ''))
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

  const handleSave = async () => {
    setError('');
    setSuccess('');
    setSaving(true);
    try {
      const invalid = (news.sources || []).findIndex(source => newsSourceError(source));
      if (invalid >= 0) {
        setError(`Источник ${invalid + 1}: ${newsSourceError(news.sources[invalid])}`);
        document.getElementById(`news-source-${invalid}-${news.sources[invalid].title?.trim() ? 'url' : 'title'}`)?.focus();
        return;
      }
      const payload = { ...news, sources: publicNewsSources(news.sources) };
      if (isNew) {
        const res = await contentApi.createNews(payload);
        setSuccess('Создано!');
        navigate(`/admin/news/${res.data.id}`, { replace: true });
      } else {
        const patch = changedNewsFields(savedNews.current, payload, Object.keys(emptyNews));
        if (Object.keys(patch).length) await contentApi.updateNews(id, patch);
        savedNews.current = payload;
        setSuccess('Сохранено!');
      }
    } catch (err) {
      setError(getErrorMessage(err, 'Ошибка сохранения'));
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
          <Button variant="ghost" size="icon" onClick={() => navigate('/admin/news')}>
            <ArrowLeft className="h-5 w-5" />
          </Button>
          <div>
            <h1 className="text-2xl font-bold">{isNew ? 'Новая новость' : news.title || 'Редактирование'}</h1>
            {!isNew && <p className="text-sm text-muted-foreground">/{news.slug}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {!isNew && news.slug && (
            <Button variant="outline" onClick={() => window.open(`/news/${news.slug}`, '_blank')}>
              <ExternalLink className="mr-2 h-4 w-4" />Предпросмотр
            </Button>
          )}
          <Select value={news.status} onValueChange={(v) => setNews(p => ({ ...p, status: v }))}>
            <SelectTrigger className="w-[150px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="draft">Черновик</SelectItem>
              <SelectItem value="published">Опубликовать</SelectItem>
              <SelectItem value="archived">В архив</SelectItem>
            </SelectContent>
          </Select>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
            Сохранить
          </Button>
        </div>
      </div>

      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      {success && <Alert><AlertDescription>{success}</AlertDescription></Alert>}

      <Tabs defaultValue="main" className="space-y-6">
        <TabsList>
          <TabsTrigger value="main">Основное</TabsTrigger>
          <TabsTrigger value="content">Содержимое ({news.modules?.length || 0})</TabsTrigger>
          <TabsTrigger value="seo">SEO</TabsTrigger>
        </TabsList>

        {/* Main Tab */}
        <TabsContent value="main" className="space-y-6">
          <div className="grid md:grid-cols-2 gap-6">
            <Card>
              <CardHeader>
                <CardTitle>Основная информация</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <Label>Заголовок</Label>
                  <Input
                    value={news.title}
                    onChange={(e) => setNews(p => ({
                      ...p,
                      title: e.target.value,
                      slug: p.slug || generateSlug(e.target.value)
                    }))}
                    placeholder="Заголовок новости"
                  />
                </div>
                <div className="space-y-2">
                  <Label>URL (slug)</Label>
                  <Input
                    value={news.slug}
                    onChange={(e) => setNews(p => ({ ...p, slug: e.target.value }))}
                  />
                </div>
                <div className="space-y-2">
                  <Label>Краткое описание</Label>
                  <Textarea
                    value={news.excerpt || ''}
                    onChange={(e) => setNews(p => ({ ...p, excerpt: e.target.value }))}
                    rows={3}
                    placeholder="Краткое описание для превью"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <Checkbox id="important-news"
                    checked={news.important === true}
                    onCheckedChange={(v) => setNews(p => ({ ...p, important: v }))}
                  />
                  <Label htmlFor="important-news">Важная новость</Label>
                </div>
                <MediaSelector
                  value={news.cover_image}
                  onChange={(cover_image) => setNews(p => ({ ...p, cover_image }))}
                  label="Обложка новости"
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Источники</CardTitle></CardHeader>
              <CardContent className="space-y-4">
                {(news.sources || []).map((source, index) => <div key={index} className="space-y-2 rounded-md border p-3">
                  <Label htmlFor={`news-source-${index}-title`}>Название источника {index + 1}</Label>
                  <Input id={`news-source-${index}-title`} value={source.title} maxLength={200} onChange={event => setNews(current => ({ ...current, sources: current.sources.map((item, position) => position === index ? { ...item, title: event.target.value } : item) }))} />
                  <Label htmlFor={`news-source-${index}-url`}>URL источника {index + 1}</Label>
                  <Input id={`news-source-${index}-url`} type="url" inputMode="url" value={source.url} maxLength={2048} placeholder="https://example.com/publication" onChange={event => setNews(current => ({ ...current, sources: current.sources.map((item, position) => position === index ? { ...item, url: event.target.value } : item) }))} />
                  <Button type="button" variant="outline" onClick={() => setNews(current => ({ ...current, sources: current.sources.filter((_, position) => position !== index) }))} aria-label={`Удалить источник ${index + 1}`}>Удалить</Button>
                </div>)}
                <Button type="button" variant="outline" onClick={() => setNews(current => ({ ...current, sources: [...(current.sources || []), { title: '', url: '' }] }))}>Добавить источник</Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Читайте также</CardTitle></CardHeader>
              <CardContent>
                <RelatedArticlesSelector value={news.related_article_ids || []} onChange={(ids) => setNews(p => ({ ...p, related_article_ids: ids }))} />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Теги</CardTitle>
              </CardHeader>
              <CardContent>
                <TagSelector
                  value={news.tags}
                  onChange={(tags) => setNews(p => ({ ...p, tags }))}
                  placeholder="Выберите или добавьте тег..."
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Связанные люди</CardTitle>
              </CardHeader>
              <CardContent>
                <PersonSelector
                  value={news.related_person_ids || []}
                  onChange={(ids) => setNews(p => ({ ...p, related_person_ids: ids }))}
                  placeholder="Выберите людей..."
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Связанные команды</CardTitle></CardHeader>
              <CardContent>
                <ContentRelationSelector
                  type="team"
                  value={news.related_team_ids || []}
                  onChange={(ids) => setNews(p => ({ ...p, related_team_ids: ids }))}
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Связанные шоу</CardTitle></CardHeader>
              <CardContent>
                <ContentRelationSelector
                  type="show"
                  value={news.related_show_ids || []}
                  onChange={(ids) => setNews(p => ({ ...p, related_show_ids: ids }))}
                />
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* Content Tab with ModuleEditor */}
        <TabsContent value="content">
          <Card>
            <CardHeader>
              <CardTitle>Содержимое новости</CardTitle>
            </CardHeader>
            <CardContent>
              <ModuleEditor
                contentType="news"
                modules={news.modules || []}
                onChange={(modules) => setNews(p => ({ ...p, modules }))}
              />
            </CardContent>
          </Card>
        </TabsContent>

        {/* SEO Tab */}
        <TabsContent value="seo">
          <Card>
            <CardHeader>
              <CardTitle>SEO настройки</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Meta Title</Label>
                <Input
                  value={news.seo?.meta_title || ''}
                  onChange={(e) => setNews(p => ({ ...p, seo: { ...p.seo, meta_title: e.target.value } }))}
                  placeholder="Заголовок для поисковиков"
                />
              </div>
              <div className="space-y-2">
                <Label>Meta Description</Label>
                <Textarea
                  value={news.seo?.meta_description || ''}
                  onChange={(e) => setNews(p => ({ ...p, seo: { ...p.seo, meta_description: e.target.value } }))}
                  rows={3}
                  placeholder="Описание для поисковиков"
                />
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
