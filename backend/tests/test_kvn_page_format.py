"""Opt-in KVN modules contract; no live database required."""
import copy
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from models.content import KVN, KVNCreate, KVNUpdate
from services.competitions import save_season, sync_from_kvn_page
from services.memberships import PersonLookup
from services.season_projection import rebuild_season_projection, retry_season_projection
from routes import content_kvn
from test_season_projection import db_for, page_doc, season_doc, run
from test_visibility_matrix import visibility, find_adjacent_seasons


@pytest.mark.parametrize('model', [KVN, KVNCreate, KVNUpdate])
def test_marker_roundtrip_and_unknown_values(model):
    base = {} if model is KVNUpdate else dict(title='Overview', slug='2021', name='Overview')
    assert model(**base, page_format='modules').model_dump()['page_format'] == 'modules'
    with pytest.raises(ValidationError):
        model(**base, page_format='season')


@pytest.mark.parametrize('path', ['kvn/league/2021', 'kvn/league/overview-2022'])
def test_marked_read_skips_adjacent_season_synthesis(visibility, monkeypatch, path):
    monkeypatch.setattr(content_kvn, 'find_adjacent_seasons', find_adjacent_seasons)
    docs = [dict(_id='p'+str(year), id='p'+str(year), title='Overview', slug=slug,
                 parent_id='league', full_path='kvn/league/'+slug, status='published',
                 page_format='modules', modules=[{'type':'text_block','data':{'content':'Sentinel'}}])
            for year,slug in [(2021,'2021'),(2022,'overview-2022')]]
    visibility.db.kvn.docs = copy.deepcopy(docs)
    for _ in range(2):
        response = visibility.client.get('/api/content/kvn/by-path/'+path)
        assert response.status_code == 200, response.text
        assert response.json()['page_format'] == 'modules'
        assert not response.json().get('season_data')
        assert response.json()['modules'][0]['data']['content'] == 'Sentinel'
    assert visibility.db.kvn.docs == docs


@pytest.mark.parametrize('canonical', [False, True])
@pytest.mark.parametrize('by_path', [False, True])
def test_inconsistent_marked_read_conflicts_even_after_cache_hit(visibility, canonical, by_path):
    doc = dict(_id='marked',id='marked',title='Overview',slug='marked',full_path='kvn/marked',
               status='published',page_format='modules',modules=[])
    visibility.db.kvn.docs=[doc]
    url='/api/content/kvn/'+('by-path/kvn/' if by_path else '')+'marked'
    assert visibility.client.get(url).status_code==200
    if canonical:
        visibility.db.seasons.docs=[dict(_id='season',page_collection='kvn',page_id='marked')]
    else:
        doc['season_data']={'year':2021}
    response=visibility.client.get(url)
    assert response.status_code==409, response.text


@pytest.mark.parametrize('write_page', [False, True])
@pytest.mark.parametrize('existing', [False, True])
def test_canonical_writer_rejects_marked_page_before_domain_change(write_page, existing):
    original={**season_doc(),'updated_at':'v1'} if existing else None
    page={**page_doc(),'page_format':'modules'}
    page.pop('season_data')
    db=db_for(original,page)
    before=copy.deepcopy((db.kvn.docs,db.seasons.docs,db.participations.docs))
    with pytest.raises(HTTPException) as exc:
        run(save_season(db,season_doc(),write_page=write_page,people=PersonLookup(),
                        expected_updated_at='v1' if existing else None))
    assert exc.value.status_code==409
    assert (db.kvn.docs,db.seasons.docs,db.participations.docs)==before


def test_projection_page_patch_cannot_introduce_marker():
    db=db_for({**season_doc(),'updated_at':'v1'},page_doc())
    before=copy.deepcopy((db.kvn.docs,db.seasons.docs))
    with pytest.raises(HTTPException) as exc:
        run(save_season(db,season_doc(),write_page=True,people=PersonLookup(),
                        expected_updated_at='v1',page_patch={'page_format':'modules'}))
    assert exc.value.status_code==409
    assert (db.kvn.docs,db.seasons.docs)==before


def test_rebuild_rejects_marked_page_without_overwriting_canonical_outcome():
    original={**season_doc(),'updated_at':'v1'}
    db=db_for(original,{**page_doc(),'page_format':'modules'})
    before=copy.deepcopy((db.kvn.docs,db.seasons.docs,db.participations.docs))
    with pytest.raises(HTTPException) as exc:
        run(rebuild_season_projection(db,original,people=PersonLookup()))
    assert exc.value.status_code==409
    assert (db.kvn.docs,db.seasons.docs,db.participations.docs)==before


def test_retry_marks_conflict_but_never_overwrites_marked_page_or_participations():
    db=db_for({**season_doc(),'updated_at':'v1'},page_doc(),
              fail_page_update=({'season_data'},RuntimeError('interrupted')))
    failed=run(save_season(db,season_doc(),write_page=True,people=PersonLookup(),expected_updated_at='v1'))
    assert failed['projection_status']=='error'
    db.kvn.docs[0]['page_format']='modules'
    before=copy.deepcopy(db.kvn.docs)
    canonical=copy.deepcopy(db.seasons.docs[0])
    with pytest.raises(HTTPException) as exc:
        run(retry_season_projection(db,canonical['_id'],canonical['updated_at']))
    assert exc.value.status_code==409
    assert db.kvn.docs==before
    assert db.seasons.docs[0]['updated_at']==canonical['updated_at']
    assert db.seasons.docs[0]['_projection']['state']=='error'
    assert '_write_claim' not in db.seasons.docs[0]


def test_marked_page_bootstrap_is_skipped_without_creating_canonical_record():
    page={**page_doc(),'page_format':'modules'}
    page.pop('season_data')
    db=db_for(None,page)
    before=copy.deepcopy(db.kvn.docs)
    assert run(sync_from_kvn_page(db,page)) is None
    assert db.kvn.docs==before and db.seasons.docs==[]


def test_public_season_keeps_projection_error_when_serialized_twice():
    from services.season_projection import public_season
    private={**season_doc(),'_projection':{'state':'error'}}
    assert public_season(public_season(private))['projection_status']=='error'
