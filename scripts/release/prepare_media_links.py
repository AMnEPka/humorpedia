"""Rewrite only verified recovered gallery media references in an offline copy."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from services.modx_content import rewrite_links
from reconcile_copy import load_rows,indexed,strict_hash,rollback,digest

class ExactMediaMapper:
    def __init__(self,mapping):self.mapping=mapping
    def map(self,value):
        u=urlsplit(value)
        if u.netloc and u.hostname not in('humorpedia.ru','www.humorpedia.ru'):return value
        target=self.mapping.get(u.path)
        return urlunsplit(('','',target,u.query,u.fragment))if target else value


def patch(rows,mapping):
    mapper=ExactMediaMapper(mapping)
    def walk(value):
        if isinstance(value,str):return rewrite_links(value,mapper)if '<'in value else mapper.map(value)
        if isinstance(value,list):return [walk(v)for v in value]
        if isinstance(value,dict):return {k:walk(v)for k,v in value.items()}
        return value
    result=copy.deepcopy(rows)
    for row in result:
        if row['kind']not in{'people','teams','kvn','shows','articles','news','quizzes','cities'}:continue
        doc=row['document']
        for field in('modules','content','description','season_data'):
            if field in doc:doc[field]=walk(doc[field])
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--current',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--media',type=Path,required=True);p.add_argument('--out-dir',type=Path,required=True);args=p.parse_args()
    manifest=json.loads(args.manifest.read_text(encoding='utf-8'));mapping={}
    for a in manifest['assets']:
        target=(args.media/a['target_url'].removeprefix('/media/')).resolve();target.relative_to(args.media.resolve())
        if digest(target)!=a['sha256']:raise ValueError('Recovered image mismatch')
        if a['old_url']in mapping:raise ValueError('Duplicate mapping')
        mapping[a['old_url']]=a['target_url']
    rows=load_rows(args.current);result=patch(rows,mapping)
    if strict_hash(patch(result,mapping))!=strict_hash(result):raise ValueError('Non-idempotent media mapping')
    changes=[]
    for index,(before,after)in enumerate(zip(rows,result)):
        if strict_hash(before)!=strict_hash(after):
            identity=next(iter(indexed([before])));changes.append({'kind':identity[0],'identity':identity[1],'before':before,'after':after,'position':index})
    if strict_hash(rollback(result,changes))!=strict_hash(rows):raise ValueError('Rollback mismatch')
    args.out_dir.mkdir(parents=True,exist_ok=False);out=args.out_dir/'release-copy.jsonl';out.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n'for r in result),encoding='utf-8')
    (args.out_dir/'rollback.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'source_sha256':digest(args.current),'media_manifest_sha256':digest(args.manifest),'output_sha256':digest(out),'rows':len(result),'changed_rows':len(changes),'verified_mapping_count':len(mapping),'repeat_changes':0,'rollback_exact':True}
    (args.out_dir/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report))

if __name__=='__main__':main()
