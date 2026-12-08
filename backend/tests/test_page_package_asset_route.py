import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from routes import page_packages


@pytest.mark.parametrize('entity_key', ['2c8c0d89-515c-433e-ab68-9f75e7e2e625', '2C8C0D89-515C-433E-AB68-9F75E7E2E625'])
def test_published_asset_uses_stored_filename_and_preserves_uuid_spelling(monkeypatch, tmp_path, entity_key):
    asset = {'id': 'photo', 'ext': 'png', 'mime': 'image/png'}
    doc = {'entity_key': entity_key, 'assets': [asset], 'kind': 'person', 'status': 'applied', 'target_id': 'person'}
    db = SimpleNamespace(page_package_entities=SimpleNamespace(find_one=AsyncMock(return_value={'package_id': 'package'})),
                         page_package_imports=SimpleNamespace(find_one=AsyncMock(return_value=doc)))
    class Db:
        page_package_entities = db.page_package_entities
        page_package_imports = db.page_package_imports

        def __getitem__(self, key):
            return SimpleNamespace(find_one=AsyncMock(return_value=None))

    monkeypatch.setattr(page_packages, 'get_db', AsyncMock(return_value=Db()))
    monkeypatch.setattr(page_packages.service, 'storage', lambda: tmp_path)
    image = tmp_path / 'published' / entity_key / 'photo.png'
    image.parent.mkdir(parents=True)
    image.write_bytes(b'image fixture')
    response = asyncio.run(page_packages.published_asset(entity_key, 'photo.png'))
    assert Path(response.path) == image
    assert response.media_type == 'image/png'
    doc['status'] = 'staged'
    with pytest.raises(HTTPException) as error:
        asyncio.run(page_packages.published_asset(entity_key, 'photo.png'))
    assert error.value.status_code == 404
