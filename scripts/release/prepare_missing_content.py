"""Prepare missing legacy content on an offline release copy; never writes MongoDB."""
from __future__ import annotations
import argparse,copy,html,json,re,sys,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from services.modx_dump import load_modx_site
from services.modx_content import LinkMapper,clean_html,plain_text,image_url
from reconcile_copy import load_rows,indexed,normalized,strict_hash,rollback,digest

KVN_IDS=[1541,1593,1595,1596,1597,1598,1599,1600,1601,1602,1604,1605,1606,1607,1608,1609,1610,1611,1612,1613,1614,2396,2536,2537,3072,3630,3647,3681]
TEAM_MATCHES={3514:'4e187359-abb7-4777-b2f9-76ec3ffc9e8e',3515:'50da9a54-a6b0-4b41-a032-95b498f19670',3523:'b870763e-cf45-4b67-a7ab-096d4789f3f6',3719:'9c4184db-5e64-4876-ab0d-e896676aa23c',3720:'ccb20a25-9b3f-4a38-a6c4-f83f74865d66',3729:'a89c542f-00dc-4c17-a7bf-50559963d385',3732:'d2f62b0e-95bf-4705-8c19-9103e0284403',3715:'b9c1c759-c9b4-42b7-8829-0801e8576998'}
SEASON_MATCHES={1553:'4acdaef7-4069-4e2c-837a-61f55bfd615d',1554:'ea230eef-022f-405c-921f-b2c73ebd40ad',3693:'9d8d76ad-e318-412f-88d4-1f34145cc6a8',3756:'df711bf1-1101-4a55-a83e-5c55f7e6feaa'}
OMITTED={'ad_250','ad_block_120','tags','popular_articles','post_footer'}


def stable_id(resource_id):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,f'https://humorpedia.ru/legacy/modx/site_content/{resource_id}'))


def clean_source(value,mapper):
    for token in re.findall(r'\[\[.*?\]\]',html.unescape(value or ''),re.S):
        decoded=html.unescape(token)
        if not re.match(r'^\[\[\$yandexAds_adder(?:\?|\]\])',decoded) and not re.match(r'^\[\[~\d+[^\]]*\]\]$',decoded):
            raise ValueError('Unresolved meaningful MODX token: '+decoded[:100])
    result=clean_html(value or '',mapper)
    if '[['in result or ']]'in result:
        raise ValueError('Unresolved legacy syntax after mapping')
    return result


def legacy_modules(site,rid,mapper):
    modules=[];audit=[]
    for i,s in enumerate(site.migx_sections(rid)):
        form=s.get('MIGX_formname')
        if str(s.get('hide_section')or'').lower()in('1','true'):
            audit.append({'index':i,'reason':'hidden','form':form});continue
        if s.get('copy_from_origin')or s.get('is_static'):
            raise ValueError(f'{rid}: copied/static section requires expansion')
        if form in OMITTED:
            audit.append({'index':i,'reason':'noneditorial_widget','form':form});continue
        if form not in ('text','table','info'):
            raise ValueError(f'{rid}: unsupported meaningful section {form}')
        pieces=[s.get('subtitle')or'',s.get('table')or'',s.get('content')or'']if form=='info'else[s.get('content')or'']
        content='\n'.join(filter(None,(clean_source(v,mapper)for v in pieces)))
        if not content.strip():continue
        title=plain_text(s.get('title')or'')
        modules.append({'id':str(uuid.uuid5(uuid.NAMESPACE_URL,f'legacy:{rid}:section:{i}')),'type':'text_block','order':len(modules),'visible':True,'title':title,'data':{'title':title,'anchor_id':s.get('id')or f'legacy-{rid}-{i}','content':content}})
    if not modules and site.resources[rid].get('content'):
        modules=[{'id':str(uuid.uuid5(uuid.NAMESPACE_URL,f'legacy:{rid}:body')),'type':'text_block','order':0,'visible':True,'title':'','data':{'title':'','content':clean_source(site.resources[rid]['content'],mapper)}}]
    return modules,audit


def merge_team(current,imported):
    result=copy.deepcopy(current)
    if result.get('old_id')not in(None,imported['old_id']):raise ValueError('Existing old_id conflicts')
    result['old_id']=imported['old_id']
    result['old_urls']=list(dict.fromkeys([*(result.get('old_urls')or[]),*imported['old_urls']]))
    # Existing editorial content and status always win; add source sections separately.
    for field in ('facts','social_links'):
        dest=result.setdefault(field,{})
        for k,v in (imported.get(field)or{}).items():
            if v and dest.get(k)in(None,''):dest[k]=v
    for field in ('logo','description'):
        if not result.get(field)and imported.get(field):result[field]=copy.deepcopy(imported[field])
    result['facts_order']=list(dict.fromkeys([*(result.get('facts_order')or[]),*(result.get('facts')or{})]))
    result['tags']=list(dict.fromkeys([*(result.get('tags')or[]),*(imported.get('tags')or[])]))
    result.setdefault('modules',[])
    known={m.get('id')for m in result['modules']}
    for module in imported.get('modules',[]):
        if module['type']in('text_block','timeline')and module['id']not in known:
            value=copy.deepcopy(module);value['order']=len(result['modules']);result['modules'].append(value);known.add(module['id'])
    return result


def prepare(rows,site,inventory):
    from models.content import KVN,Team,Article
    from services.modx_show_teams import build_show_team
    from services.modx_people import _timestamp
    from services.link_resolver import URL_BUILDERS
    result=copy.deepcopy(rows);byid={(r['kind'],str(r['document']['_id'])):r['document']for r in result};byold={}
    for r in result:
        old=normalized(r['document'].get('old_id'))
        if isinstance(old,int):byold[old]=(r['kind'],r['document'])
    report={'imports':[],'identity_links':[],'omitted_sections':[],'source_limitations':[]}
    team_ids=[r['old_id']for r in inventory if not r['new_matches']and r['template']=='Команда КВН']
    known={old:URL_BUILDERS[kind](doc)for old,(kind,doc)in byold.items()if kind in URL_BUILDERS}
    for rid,id in {**TEAM_MATCHES,**SEASON_MATCHES}.items():
        kind='teams'if rid in TEAM_MATCHES else'kvn';known[rid]=URL_BUILDERS[kind](byid[(kind,id)])
    for rid in team_ids:
        if rid not in TEAM_MATCHES:
            slug='sbornaya-misis-stary-oskol'if rid==3725 else site.resources[rid]['alias']
            known[rid]='/kvn/teams/'+slug
    paths={}
    def kvn_path(rid):
        if rid in byold:return byold[rid][1]['full_path']
        if rid not in KVN_IDS:raise ValueError(f'Missing KVN ancestor {rid}')
        if rid in paths:return paths[rid]
        r=site.resources[rid];paths[rid]=kvn_path(r['parent'])+'/'+r['alias'];return paths[rid]
    for rid in KVN_IDS:known[rid]='/'+kvn_path(rid)
    known[3749]='/articles/support';known[35]='/articles/terms'
    mapper=LinkMapper(site,known_urls=known)
    for rid in KVN_IDS:
        if rid in byold:continue
        r=site.resources[rid];parent=byold.get(r['parent'])
        if parent is None:raise ValueError(f'{rid}: missing ordered parent')
        pd=parent[1];modules,omitted=legacy_modules(site,rid,mapper);poster=image_url(site.tv(rid,'img'))
        if not modules:raise ValueError(f'{rid}: no content')
        doc=KVN(_id=stable_id(rid),title=r['pagetitle'],name=r['pagetitle'],slug=r['alias'],status='published',page_format='modules',parent_id=str(pd.get('id')or pd['_id']),level=int(normalized(pd.get('level',0)))+1,full_path=kvn_path(rid),modules=modules,tags=site.tags_of(rid),description=r.get('description')or'',poster={'url':poster,'alt':r['pagetitle']}if poster else None).model_dump(mode='json',by_alias=True)
        doc.update({'id':doc['_id'],'old_id':rid,'old_urls':['/'+r['uri'].strip('/')],'created_at':_timestamp(r.get('createdon')),'updated_at':_timestamp(r.get('editedon')or r.get('createdon'))})
        doc.pop('season_data',None);result.append({'kind':'kvn','document':doc});byold[rid]=('kvn',doc);byid[('kvn',doc['id'])]=doc
        children=pd.setdefault('child_kvn_ids',[])
        if doc['id']not in children:children.append(doc['id'])
        report['imports'].append({'kind':'kvn','old_id':rid,'id':doc['id'],'url':known[rid],'modules':len(modules)})
        report['omitted_sections'] += [{'old_id':rid,**a}for a in omitted]
    approved_module_ids=[1585,1586,1587,1588,1589,1590,1591,1592,1594,2333,1603]
    seasons=[r['document']for r in result if r['kind']=='seasons']
    for rid in approved_module_ids:
        d=byold[rid][1]
        if d['_id']!=stable_id(rid)or d.get('season_data')or any(s.get('page_collection')=='kvn'and s.get('page_id')in(d.get('_id'),d.get('id'))for s in seasons):
            raise ValueError(f'Approved modules format identity/season conflict {rid}')
        d['page_format']='modules'
    report['approved_module_pages']=approved_module_ids
    for rid in team_ids:
        if rid in byold and rid not in TEAM_MATCHES:continue
        payload,extra,warnings=build_show_team(site,rid,mapper)
        payload['team_type']='kvn';payload['show_id']=None;payload['full_path']=None
        for i,module in enumerate(payload['modules']):module['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,f'legacy-team:{rid}:section:{i}'))
        # Guard the shared converter from dropping unknown chunks.
        for section in site.migx_sections(rid):
            for field in ('content','table','subtitle'):clean_source(section.get(field)or'',mapper)
        if any('не перенесена'in w for w in warnings):raise ValueError(f'{rid}: {warnings}')
        if rid in TEAM_MATCHES:
            current=byid[('teams',TEAM_MATCHES[rid])];merged=merge_team(current,{**payload,**extra});current.clear();current.update(merged)
            report['identity_links'].append({'kind':'teams','old_id':rid,'id':TEAM_MATCHES[rid],'status_preserved':current['status']})
        else:
            payload['slug']=known[rid].rsplit('/',1)[1]
            if any(d.get('slug')==payload['slug']and d.get('team_type','kvn')=='kvn'for(k,_),d in byid.items()if k=='teams'):raise ValueError(f'Team slug collision {rid}')
            tag=payload['name'];taken={str(d.get('primary_tag','')).casefold()for(k,_),d in byid.items()if k in('teams','people')}
            if tag.casefold()in taken:tag += ' ('+(payload.get('facts',{}).get('Город')or str(rid))+')'
            if tag.casefold()in taken:raise ValueError(f'Primary tag collision {rid}')
            doc=Team(_id=stable_id(rid),primary_tag=tag,**payload).model_dump(mode='json',by_alias=True);doc.update(extra);doc['id']=doc['_id']
            if tag.casefold()not in {t.casefold()for t in doc.get('tags',[])}:doc.setdefault('tags',[]).append(tag)
            doc['updated_at']=_timestamp(site.resources[rid].get('editedon')or site.resources[rid].get('createdon'))
            result.append({'kind':'teams','document':doc});byid[('teams',doc['id'])]=doc
            report['imports'].append({'kind':'teams','old_id':rid,'id':doc['id'],'url':known[rid],'warnings':warnings})
    for rid,id in SEASON_MATCHES.items():
        d=byid[('kvn',id)];url='/'+site.resources[rid]['uri'].strip('/')
        d['old_urls']=list(dict.fromkeys([*(d.get('old_urls')or[]),url]))
        report['identity_links'].append({'kind':'kvn','old_id':rid,'id':id,'canonical_season_preserved':True})
    for rid,slug in [(35,'terms'),(3749,'support')]:
        if rid in byold:continue
        r=site.resources[rid];modules,_=legacy_modules(site,rid,mapper)
        if rid==35:report['source_limitations'].append({'old_id':35,'issue':'Legacy source contains a heading and empty layout, no terms text; P6 editorial work required'})
        if rid==3749:report['source_limitations'].append({'old_id':3749,'issue':'Legacy support payment details preserved in local copy; confirm before production publication at P6'})
        doc=Article(_id=stable_id(rid),title=r['pagetitle'],slug=slug,status='draft'if rid==35 else'published',modules=modules,tags=site.tags_of(rid)).model_dump(mode='json',by_alias=True)
        doc.update({'id':doc['_id'],'old_id':rid,'old_urls':['/'+r['uri'].strip('/')],'created_at':_timestamp(r.get('createdon')),'updated_at':_timestamp(r.get('editedon')or r.get('createdon'))});result.append({'kind':'articles','document':doc})
        report['imports'].append({'kind':'articles','old_id':rid,'id':doc['id'],'url':known[rid]})
    return result,report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--current',type=Path,required=True);p.add_argument('--sql',type=Path,required=True);p.add_argument('--inventory',type=Path,required=True);p.add_argument('--out-dir',type=Path,required=True);args=p.parse_args()
    args.out_dir.mkdir(parents=True,exist_ok=False);rows=load_rows(args.current);site=load_modx_site(str(args.sql));inventory=json.loads(args.inventory.read_text(encoding='utf-8'))
    result,report=prepare(rows,site,inventory);before=indexed(rows);after=indexed(result);changes=[];positions={k:i for i,k in enumerate(before)}
    for k in dict.fromkeys([*before,*after]):
        if strict_hash(before.get(k))!=strict_hash(after.get(k)):changes.append({'kind':k[0],'identity':k[1],'before':before.get(k),'after':after.get(k),'position':positions.get(k)})
    if strict_hash(rollback(result,changes))!=strict_hash(rows):raise ValueError('Rollback mismatch')
    repeat,_=prepare(result,site,inventory)
    if strict_hash(repeat)!=strict_hash(result):raise ValueError('Repeat changed content')
    out=args.out_dir/'release-copy.jsonl';out.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n'for r in result),encoding='utf-8')
    (args.out_dir/'rollback.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
    report.update({'input_sha256':digest(args.current),'sql_sha256':digest(args.sql),'output_sha256':digest(out),'rows_before':len(rows),'rows_after':len(result),'changed_rows':len(changes),'rollback_exact':True,'repeat_changes':0})
    (args.out_dir/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:len(v)if isinstance(v,list)else v for k,v in report.items()},ensure_ascii=False))

if __name__=='__main__':main()
