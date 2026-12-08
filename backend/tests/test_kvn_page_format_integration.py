"""Real Mongo/HTTP format contract. Uses existing owned UUID season fixture."""
import asyncio
import copy
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from models.content import KVNUpdate
from services import season_projection
from services.competitions import save_season, sync_from_kvn_page
from services.memberships import PersonLookup
from services.cache import cache_service
from test_season_write_integration import season_api, snapshot


@pytest.fixture
def api(season_api):
    cache_service.invalidate_kvn()
    cache_service.invalidate_kvn_children()
    cache_service.breadcrumbs.clear()
    return season_api


def create_modules(client, slug='overview-2021'):
    response=client.post('/api/content/kvn',json={
        'title':'Overview','name':'Overview','slug':slug,'parent_id':'league',
        'page_format':'modules','status':'published',
        'modules':[{'id':'sentinel','type':'text_block','order':0,'visible':True,
                    'data':{'content':'<h2>Overview sentinel</h2><table><tbody><tr><td>Cell</td></tr></tbody></table>'}}],
    })
    assert response.status_code==200,response.text
    return response.json()['id']


def test_create_update_read_cache_and_validation(api):
    client,db,_=api
    for slug in ('overview-2021','overview-2022'):
        id=create_modules(client,slug)
        url='/api/content/kvn/'+id
        page=client.get(url+'?raw=true').json()
        assert page['page_format']=='modules' and 'season_data' not in page
        stored=client.portal.call(db.kvn.find_one,{'id':id})
        assert 'season_data' not in stored
        assert client.portal.call(db.seasons.count_documents,{'page_id':str(stored['_id'])})==0
        for _ in range(2):
            read=client.get('/api/content/kvn/by-path/'+page['full_path'])
            assert read.status_code==200,read.text
            assert 'season_data' not in read.json()
            assert read.json()['modules']==page['modules']
        saved=client.put(url,json={'title':'Renamed','expected_updated_at':page['updated_at']})
        assert saved.status_code==200,saved.text
        assert saved.json()['page_format']=='modules'
        assert client.get('/api/content/kvn/by-path/'+page['full_path']).json()['title']=='Renamed'
        before=snapshot(client,db)
        for bad,status in [({'page_format':None},409),({'page_format':'auto'},422),
                           ({'season_data':{'year':2021}},409),
                           ({'title':'stale','expected_updated_at':page['updated_at']},409)]:
            response=client.put(url,json=bad)
            assert response.status_code==status,response.text
            assert snapshot(client,db)==before
    before=snapshot(client,db)
    response=client.post('/api/content/kvn',json={'title':'Bad','name':'Bad','slug':'bad',
                        'page_format':'modules','season_data':{'year':2021}})
    assert response.status_code==409,response.text
    assert snapshot(client,db)==before


@pytest.mark.parametrize('missing_projection',[False,True])
def test_canonical_page_cannot_be_marked_and_inconsistent_reads_fail_closed(api,missing_projection):
    client,db,season_id=api
    url='/api/content/kvn/page-1'
    before=snapshot(client,db)
    assert client.put(url,json={'page_format':'modules','season_data':{},
                               'expected_updated_at':None,'expected_season_updated_at':None}).status_code==409
    assert snapshot(client,db)==before
    page=client.get(url).json()
    path_url='/api/content/kvn/by-path/'+page['full_path']
    assert client.get(path_url).status_code==200
    change={'$set':{'page_format':'modules'}}
    if missing_projection:change['$unset']={'season_data':''}
    client.portal.call(db.kvn.update_one,{'_id':'page-1'},change)
    for target in [url,url+'?raw=true',path_url,path_url]:
        response=client.get(target)
        assert response.status_code==409,response.text
    canonical=client.portal.call(db.seasons.find_one,{'_id':season_id})
    before=snapshot(client,db)
    response=client.put('/api/competitions/seasons/'+season_id,json={
        'description':'Must not overwrite','expected_updated_at':canonical['updated_at']})
    assert response.status_code==409,response.text
    assert snapshot(client,db)==before
    # Direct canonical conflict must leave a durable recovery-journal event.
    assert client.portal.call(db.season_projection_recoveries.count_documents, {'kind':'page_format_conflict'})==1
    client.portal.call(db.season_projection_recoveries.delete_many, {})
    # /sync is a bulk operation: report and journal the error even without projection.
    client.portal.call(db.users.update_one,{'_id':'editor'},{'$set':{'role':'admin'}})
    response=client.post('/api/competitions/sync')
    assert response.status_code==200,response.text
    assert snapshot(client,db)==before
    assert response.json()['errors']
    assert client.portal.call(db.season_projection_recoveries.count_documents, {'kind':'page_format_conflict'})==1
    assert client.post('/api/competitions/sync').status_code==200
    assert client.portal.call(db.season_projection_recoveries.count_documents, {'kind':'page_format_conflict'})==1


@pytest.mark.parametrize('marker_first',[False,True])
def test_marker_and_nonprojecting_canonical_bootstrap_serialize(api,monkeypatch,marker_first):
    client,db,_=api
    page={'_id':'race','id':'race','title':'Race','name':'Race','slug':'race-2024',
          'full_path':'kvn/vl-kvn/race-2024','status':'published','updated_at':'2026-01-01T00:00:00Z'}
    client.portal.call(db.kvn.insert_one,copy.deepcopy(page))
    from test_season_projection import season_doc
    proposed={**season_doc(),'_id':'race-season','page_id':'race','page_path':page['full_path']}
    entered,release=threading.Event(),threading.Event()
    method='_claim_season' if marker_first else '_project'
    original=getattr(season_projection,method)
    async def pause(*args,**kwargs):
        entered.set()
        assert await asyncio.to_thread(release.wait,10)
        return await original(*args,**kwargs)
    monkeypatch.setattr(season_projection,method,pause)
    async def bootstrap():
        try:
            return await save_season(db,proposed,write_page=False,people=PersonLookup())
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(max_workers=1) as pool:
        first=pool.submit(client.portal.call,bootstrap)
        try:
            assert entered.wait(5)
            response=client.put('/api/content/kvn/race',json={'page_format':'modules','expected_updated_at':page['updated_at']})
            assert response.status_code==(200 if marker_first else 409),response.text
        finally:release.set()
        result=first.result()
    current=client.portal.call(db.kvn.find_one,{'_id':'race'})
    if marker_first:
        assert result==409
        assert current['page_format']=='modules'
        assert client.portal.call(db.seasons.count_documents,{'_id':'race-season'})==0
    else:
        assert result['projection_status']=='ready'
        assert 'page_format' not in current and 'season_data' not in current
        assert current['updated_at']!=page['updated_at']
        assert client.put('/api/content/kvn/race',json={'page_format':'modules'}).status_code==409
    assert '_season_write_claim' not in current


def test_stale_marker_cas_cannot_win_after_bootstrap_claim_releases(api,monkeypatch):
    client,db,_=api
    from test_season_projection import season_doc
    page={'_id':'late','id':'late','title':'Late','slug':'late','status':'published','updated_at':'v1'}
    client.portal.call(db.kvn.insert_one,page)
    entered,release=threading.Event(),threading.Event()
    cls=type(db.kvn)
    original=cls.update_one
    async def pause(collection,query,update,*args,**kwargs):
        if collection.name=='kvn' and update.get('$set',{}).get('page_format')=='modules':
            entered.set()
            assert await asyncio.to_thread(release.wait,10)
        return await original(collection,query,update,*args,**kwargs)
    monkeypatch.setattr(cls,'update_one',pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first=pool.submit(client.put,'/api/content/kvn/late',json={'page_format':'modules'})
        try:
            assert entered.wait(5)
            proposed={**season_doc(),'_id':'late-season','page_id':'late'}
            async def bootstrap():return await save_season(db,proposed,write_page=False,people=PersonLookup())
            assert client.portal.call(bootstrap)['projection_status']=='ready'
        finally:release.set()
        response=first.result()
    assert response.status_code==409,response.text
    assert 'page_format' not in client.portal.call(db.kvn.find_one,{'_id':'late'})


@pytest.mark.parametrize('conflict', [None, 'season_data', 'association'])
def test_duplicate_preserves_modules_and_rejects_inconsistent_source_before_insert(api, conflict):
    from routes import content_search
    client,db,_=api
    client.app.include_router(content_search.router,prefix='/api')
    id=create_modules(client)
    original=client.portal.call(db.kvn.find_one,{'id':id})
    if conflict=='season_data':
        client.portal.call(db.kvn.update_one,{'id':id},{'$set':{'season_data':{'year':2021}}})
    elif conflict=='association':
        client.portal.call(db.seasons.insert_one,{'_id':'bad-association','page_id':str(original['_id']),'page_collection':'kvn'})
    before=snapshot(client,db)
    response=client.post('/api/content/kvn/'+id+'/duplicate')
    if conflict:
        assert response.status_code==409,response.text
        assert snapshot(client,db)==before
    else:
        assert response.status_code==200,response.text
        clones=[d for d in snapshot(client,db)['kvn'] if d.get('id') not in {x.get('id') for x in before['kvn']}]
        assert len(clones)==1
        assert clones[0]['page_format']=='modules' and 'season_data' not in clones[0]


def test_retry_conflict_is_durable_and_preserves_previously_committed_canonical(api):
    client,db,season_id=api
    stored=client.portal.call(db.seasons.find_one,{'_id':season_id})
    client.portal.call(db.seasons.update_one,{'_id':season_id},{'$set':{'_projection.state':'error'}})
    client.portal.call(db.kvn.update_one,{'_id':'page-1'}, {'$set':{'page_format':'modules'},'$unset':{'season_data':''}})
    before=snapshot(client,db)
    response=client.post('/api/competitions/seasons/'+season_id+'/projections/retry',json={'expected_updated_at':stored['updated_at']})
    assert response.status_code==409,response.text
    assert snapshot(client,db)==before
    assert client.portal.call(db.season_projection_recoveries.count_documents,{'kind':'page_format_conflict'})==1


def test_postcommit_replay_conflict_keeps_canonical_and_journals_without_page_write(api,monkeypatch):
    client,db,season_id=api
    stored=client.portal.call(db.seasons.find_one,{'_id':season_id})
    original=season_projection._project
    async def corrupt_then_replay(*args,**kwargs):
        # Simulate pre-existing/out-of-band inconsistency, never an allowed API write.
        await db.kvn.update_one({'_id':'page-1'},{'$set':{'page_format':'modules'},'$unset':{'season_data':''}})
        return await original(*args,**kwargs)
    monkeypatch.setattr(season_projection,'_project',corrupt_then_replay)
    rows_before=client.portal.call(db.participations.find({}).to_list,None)
    response=client.put('/api/competitions/seasons/'+season_id,json={'expected_updated_at':stored['updated_at'],'description':'Committed outcome'})
    assert response.status_code==200,response.text
    assert response.json()['projection_status']=='error'
    canonical=client.portal.call(db.seasons.find_one,{'_id':season_id})
    assert canonical['description']=='Committed outcome' and canonical['_projection']['state']=='error'
    page=client.portal.call(db.kvn.find_one,{'_id':'page-1'})
    assert page['page_format']=='modules' and 'season_data' not in page
    assert client.portal.call(db.participations.find({}).to_list,None)==rows_before
    assert client.portal.call(db.season_projection_recoveries.count_documents,{'kind':'page_format_conflict'})==1
