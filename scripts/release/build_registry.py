"""Build a source-backed public URL acceptance registry from offline snapshots."""
import argparse,json,sys,re,html,collections
from pathlib import Path
from urllib.parse import quote,urlsplit,unquote
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from reconcile_copy import load_rows,normalized,digest
from html.parser import HTMLParser

CATALOGS={1:'/',6:'/policy',9:'/contacts',14:'/news',29:'/articles',30:'/people',31:'/quizzes',33:'/shows',34:'/city',1031:'/teams',2124:'/search',2135:'/search'}
SYSTEM_IDS={2,3,4,5}
EXCLUDED_IDS={2137,2138,2139}
PUBLIC_KINDS={'people','teams','kvn','shows','news','articles','cities','quizzes'}


class SourceText(HTMLParser):
    """Read source text with browser-like inline adjacency and block boundaries."""
    boundaries = set('p div br hr li ul ol h1 h2 h3 h4 h5 h6 tr td th table section article header footer blockquote dl dt dd pre'.split())
    hidden = {'script', 'style', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.blocked = [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.blocked.append(tag)
        elif not self.blocked and tag in self.boundaries:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if self.blocked:
            if tag in self.blocked:
                self.blocked = self.blocked[:self.blocked.index(tag)]
        elif tag in self.boundaries:
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def module_text_expectations(modules):
    # Modules can acquire their own visible headings and other blocks between
    # them. A joined source prefix invents adjacency absent from both UIs.
    checks = []
    for module in modules:
        if module.get('type') != 'text_block' or module.get('visible') is False:
            continue
        parser = SourceText()
        parser.feed(str((module.get('data') or {}).get('content') or ''))
        parser.close()
        text = ' '.join(''.join(parser.parts).split())
        if text:
            checks.append(text[:65])
    return checks


def public_text_modules(document, kind):
    modules = [m for m in document.get('modules') or [] if m.get('visible') is not False]
    if kind == 'teams':
        # TeamDetailPage replaces this imported derived table with the current
        # public participations DTO, independently asserted by the HTTP checker.
        modules = [m for m in modules if not (
            m.get('type') == 'text_block' and
            str((m.get('data') or {}).get('title') or '').strip().lower().startswith('список игр команды'))]
    return modules


def expected_metadata(document, kind, path):
    """Source-derived acceptance expectations, separate SEO title and page heading."""
    def text(value):
        return ' '.join(value.split()) if isinstance(value, str) else ''
    seo = document.get('seo') if isinstance(document.get('seo'), dict) else {}
    title = text(seo.get('meta_title')) or text(document.get('title')) or 'Humorpedia'
    heading = text(document.get('title')) or text(document.get('name')) or 'Humorpedia'
    contract = 'document'
    if path == '/kvn/vl-kvn/vl-jury':
        title = heading = 'Статистика жюри Высшей лиги КВН'
        contract = 'jury_statistics'
    elif kind == 'kvn' and document.get('page_format') != 'modules' and isinstance(document.get('season_data'), dict):
        contract = 'structured_season'
    elif kind == 'teams':
        contract = 'team_participations'
    elif kind == 'people' and document.get('foreign_agent'):
        heading += '*'
    if not title.lower().endswith('| humorpedia.ru'):
        title += ' | humorpedia.ru'
    identity = document['_id']
    if isinstance(identity, dict) and set(identity) == {'$oid'}:
        identity = identity['$oid']
    return {'source_id': str(identity), 'expected_html_title': title,
            'expected_h1': heading, 'render_contract': contract}


def build(rows,inventory):
    from services.link_resolver import URL_BUILDERS
    old_ids=collections.defaultdict(list);old_urls=collections.defaultdict(list);canonical=collections.defaultdict(list)
    for row in rows:
        kind=row['kind'];d=row['document']
        if kind not in PUBLIC_KINDS:continue
        if d.get('status')not in('draft','published'):continue
        entry={'kind':kind,'document':d,'path':URL_BUILDERS[kind](d)}
        canonical[entry['path']].append(entry)
        rid=normalized(d.get('old_id'))
        if isinstance(rid,int):old_ids[rid].append(entry)
        for url in d.get('old_urls')or[]:old_urls[unquote(urlsplit(url).path).rstrip('/')].append(entry)
    legacy=[];pending=[]
    for resource in inventory:
        rid=resource['old_id'];uri='/'+resource['uri'].lstrip('/');entry={'old_id':rid,'uri':uri,'source_title':resource['title']}
        candidates=old_ids[rid]or old_urls[unquote(uri).rstrip('/')]
        targets={c['path']for c in candidates}
        if len(targets)>1:raise ValueError(f'Ambiguous old URL {rid}: {targets}')
        if targets:
            target=next(iter(targets));entry.update({'disposition':'preserved','status':200 if uri==target else 301,'location':None if uri==target else target})
        elif rid in CATALOGS:
            entry.update({'disposition':'catalog_or_static','status':301,'location':CATALOGS[rid]})
        elif rid in(7,8):entry.update({'disposition':'generated_discovery','status':200})
        elif rid in SYSTEM_IDS:entry.update({'disposition':'technical_resource','status':404,'reason':'Empty system container or dedicated legacy error resource; not encyclopedic content'})
        elif rid in EXCLUDED_IDS:entry.update({'disposition':'excluded_by_user','status':404,'reason':'Public user accounts excluded from release'})
        elif resource['template']=='Опрос':
            entry.update({'disposition':'pending_poll_decision','status':None,'reason':'User choice of archive mode pending'});pending.append(rid)
        else:raise ValueError(f'Unclassified public legacy resource {rid}: {resource["title"]}')
        legacy.append(entry)
    checks=[];duplicates=[]
    for path,entries in sorted(canonical.items()):
        if len(entries)>1:duplicates.append({'path':path,'entities':[{'kind':e['kind'],'id':e['document']['_id']}for e in entries]})
        for e in entries:
            d=e['document'];modules=public_text_modules(d,e['kind'])
            text=' '.join(str((m.get('data')or{}).get('content')or'')for m in modules if m.get('type')=='text_block')
            check={'kind':e['kind'],'path':path,'status':200,'title_contains':d.get('name')or d.get('full_name')or d.get('title'),'indexable':d.get('status')=='published','text_contains':[],'min_tables':0}
            check.update(expected_metadata(d,e['kind'],path))
            if e['kind']!='quizzes' and check['render_contract']in('document','team_participations'):
                check['min_tables']=len(re.findall(r'<table\b',text,re.I))
                check['text_contains']=module_text_expectations(modules)
            checks.append(check)
    browser=[]
    for kind in sorted(PUBLIC_KINDS):
        choices=[c for c in checks if c['kind']==kind and c['indexable']]
        if choices:browser.append(max(choices,key=lambda x:x['min_tables'])if kind=='kvn'else choices[0])
    for path in('/articles/ultimate','/shows/kontakty','/shows/gromkiy-vopros','/kvn/vl-kvn/vl-2011','/kvn/vl-kvn/vl-jury'):
        c=next((c for c in checks if c['path']==path),None)
        if c and c not in browser:browser.append(c)
    return {'legacy':legacy,'canonical':checks,'browser':browser,'privacy':{'quiz':[],'draft_episode':[]},'pending_poll_ids':pending,'canonical_collisions':duplicates,'counts':{'legacy':len(legacy),'canonical':len(checks),'classified':len(legacy)-len(pending),'pending':len(pending)}}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--copy',type=Path,required=True);p.add_argument('--inventory',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    data=build(load_rows(args.copy),json.loads(args.inventory.read_text(encoding='utf-8')));data['source_hashes']={'copy':digest(args.copy),'inventory':digest(args.inventory)}
    with args.output.open('x',encoding='utf-8')as f:json.dump(data,f,ensure_ascii=False,indent=2)
    print(json.dumps({'counts':data['counts'],'collisions':data['canonical_collisions']},ensure_ascii=False))

if __name__=='__main__':main()
