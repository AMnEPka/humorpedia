"""Prepare approved legacy poll archives and omit eight unavailable season covers."""
import argparse,copy,json,sys,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from services.modx_content import plain_text,LinkMapper
from reconcile_copy import load_rows,indexed,normalized,strict_hash,rollback,digest


def signature(module):
    data=module.get('data')or{}
    if module.get('type') == 'poll':
        return 'poll', data.get('poll_id')
    value=data.get('content')or data.get('text')or data.get('url')or''
    return module.get('type'),plain_text(value)


def insert_poll(modules,source_modules,source_index,poll):
    current=copy.deepcopy(sorted(modules,key=lambda m:normalized(m.get('order',0))))
    poll_id=poll['data']['poll_id']
    if any(m.get('type')=='poll'and(m.get('data')or{}).get('poll_id')==poll_id for m in current):return current
    def find(source):
        matches=[i for i,m in enumerate(current)if signature(m)==signature(source)]
        return matches[0]if len(matches)==1 else None
    before=next((i for source in reversed(source_modules[:source_index])if(i:=find(source))is not None),None)
    after=next((i for source in source_modules[source_index+1:]if(i:=find(source))is not None),None)
    if before is None and after is None and current:raise ValueError('No unambiguous source anchor for '+poll_id)
    if before is not None and after is not None and before>=after:raise ValueError('Source module ordering conflicts')
    position=before+1 if before is not None else after if after is not None else 0
    current.insert(position,copy.deepcopy(poll))
    for i,m in enumerate(current):m['order']=i
    return current


def validate_existing_poll(current, expected):
    """A repeated import may retain timestamps, never silently accept changed source facts."""
    fields = ('_id', 'old_id', 'question', 'options', 'status',
              'archive_mode', 'show_results_before_vote')
    changed = [field for field in fields
               if normalized(current.get(field)) != normalized(expected.get(field))]
    if changed:
        raise ValueError('Existing poll differs from approved archive: ' + ', '.join(changed))


def prepare(rows,site,audit,posters):
    from models.poll import Poll
    from models.content import Article
    from services.modx_people import _timestamp
    from services.modx_articles_news import build_content
    from services.link_resolver import URL_BUILDERS
    result=copy.deepcopy(rows);ids=indexed(result);byold={}
    for row in result:
        d=row['document'];rid=normalized(d.get('old_id'))
        if isinstance(rid,int)and row['kind']in URL_BUILDERS:byold[rid]=(row['kind'],d)
    known={rid:URL_BUILDERS[k](d)for rid,(k,d)in byold.items()};mapper=LinkMapper(site,known_urls=known)
    defs={d['old_id']:d for d in audit['definitions']if d['status']=='published'}
    report={'polls':[],'pages':[],'placements':[],'removed_posters':[],'source_limitations':{'missing_poll_definitions':audit['missing_definitions'],'aggregate_mismatches':audit['aggregate_mismatches'],'orphan_vote_polls':audit['orphan_vote_polls'],'invalid_answers':audit['invalid_answers']},'historical_total':sum(o['historical_votes']for d in defs.values()for o in d['options'])}
    for rid,definition in defs.items():
        source=site.resources[rid];poll_id=definition['_id'];key=('polls',json.dumps(poll_id));created=_timestamp(source.get('createdon'));updated=_timestamp(source.get('editedon')or source.get('createdon'))
        expected=Poll(**definition,archive_mode=True,created_at=created,updated_at=updated).model_dump(mode='json',by_alias=True);expected['show_results_before_vote']=True
        if key not in ids:
            poll=expected
            result.append({'kind':'polls','document':poll});report['polls'].append(poll_id)
        else:
            poll=ids[key]['document']
            validate_existing_poll(poll,expected)
        if rid not in byold:
            slug='poll-'+source['alias'].strip('/')
            if any(r['kind']=='articles'and r['document'].get('slug')==slug for r in result):raise ValueError('Poll article slug collision')
            identifier=str(uuid.uuid5(uuid.NAMESPACE_URL,f'https://humorpedia.ru/legacy/modx/site_content/{rid}'))
            module={'id':str(uuid.uuid5(uuid.NAMESPACE_URL,f'poll-archive-page:{rid}')),'type':'poll','order':0,'visible':True,'data':{'poll_id':poll_id}}
            doc=Article(_id=identifier,title=definition['question'],slug=slug,status='published',excerpt='Архив опроса. Голосование завершено.',modules=[module],tags=['Опросы'],created_at=created,updated_at=updated).model_dump(mode='json',by_alias=True)
            doc.update({'id':identifier,'old_id':rid,'old_urls':['/'+source['uri'].strip('/')],'published_at':_timestamp(source.get('publishedon'))or created})
            result.append({'kind':'articles','document':doc});report['pages'].append({'old_id':rid,'path':'/articles/'+slug})
    for placement in audit['placements']:
        rid,pid=placement['resource_id'],placement['old_poll_id']
        if pid not in defs:continue  # PHP already returned an empty widget for these missing definitions.
        kind='articles'if placement['kind']=='article'else'news'
        target=byold.get(rid)
        if target is None or target[0]!=kind:raise ValueError(f'Missing poll parent {rid}')
        doc=target[1];payload,_,warnings=build_content(site,rid,placement['kind'],mapper)
        source_modules=payload['modules'];matches=[i for i,m in enumerate(source_modules)if m['type']=='poll'and m['data']['poll_id']==f'legacy-poll-{pid}']
        if len(matches)!=1:raise ValueError('Ambiguous source poll placement')
        poll=copy.deepcopy(source_modules[matches[0]]);poll['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,f'legacy-poll-placement:{rid}:{pid}'))
        doc['modules']=insert_poll(doc.get('modules')or[],source_modules,matches[0],poll)
        report['placements'].append({'kind':kind,'old_id':rid,'poll_id':pid,'warnings':warnings})
    for asset in posters:
        matches=[r['document']for r in result if r['kind']=='kvn'and'/'+r['document'].get('full_path','').strip('/')==asset['page']]
        if len(matches)!=1:raise ValueError('Unknown poster page')
        doc=matches[0];poster=doc.get('poster')
        if poster is None:continue
        if not isinstance(poster,dict)or poster.get('url')!=asset['target_url']or poster.get('thumbnail')not in(None,'',asset['target_url']):raise ValueError('Poster has changed since source audit')
        doc['poster']=None;report['removed_posters'].append({'id':doc['_id'],'path':asset['page'],'removed_url':asset['target_url']})
    return result,report


def main():
    from services.modx_dump import load_modx_site
    from services.modx_polls import audit_polls,read_legacy_votes
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--current',type=Path,required=True);p.add_argument('--sql',type=Path,required=True);p.add_argument('--posters',type=Path,required=True);p.add_argument('--out-dir',type=Path,required=True);args=p.parse_args()
    rows=load_rows(args.current);site=load_modx_site(str(args.sql));audit=audit_polls(site,read_legacy_votes(str(args.sql)));posters=json.loads(args.posters.read_text(encoding='utf-8'))['unresolved']
    result,report=prepare(rows,site,audit,posters);repeat,_=prepare(result,site,audit,posters)
    if strict_hash(repeat)!=strict_hash(result):raise ValueError('Archive preparation is not idempotent')
    before=indexed(rows);after=indexed(result);positions={k:i for i,k in enumerate(before)};changes=[]
    for k in dict.fromkeys([*before,*after]):
        if strict_hash(before.get(k))!=strict_hash(after.get(k)):changes.append({'kind':k[0],'identity':k[1],'before':before.get(k),'after':after.get(k),'position':positions.get(k)})
    if strict_hash(rollback(result,changes))!=strict_hash(rows):raise ValueError('Rollback differs')
    args.out_dir.mkdir(parents=True,exist_ok=False);out=args.out_dir/'release-copy.jsonl';out.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n'for r in result),encoding='utf-8')
    (args.out_dir/'rollback.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
    report.update({'source_sha256':digest(args.current),'sql_sha256':digest(args.sql),'output_sha256':digest(out),'rows_before':len(rows),'rows_after':len(result),'changed_rows':len(changes),'rollback_exact':True,'repeat_changes':0,'vote_identities_imported':False})
    (args.out_dir/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:len(v)if isinstance(v,list)else v for k,v in report.items()},ensure_ascii=False))

if __name__=='__main__':main()
