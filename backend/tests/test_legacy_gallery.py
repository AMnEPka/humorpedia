import asyncio
import httpx
from fastapi import FastAPI
from routes.legacy_gallery import register_legacy_gallery


def test_only_existing_gallery_images_are_served_with_consistent_head(tmp_path):
    gallery=tmp_path / 'media' / 'imported' / 'assets' / 'gallery' / '1'
    gallery.mkdir(parents=True)
    (gallery/'photo.jpg').write_bytes(b'\xff\xd8gallery image')
    (gallery/'private.json').write_text('{"secret":true}')
    (tmp_path/'outside.jpg').write_bytes(b'not public')
    app=FastAPI();register_legacy_gallery(app,tmp_path/'media')
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            result=await client.get('/assets/gallery/1/photo.jpg')
            assert result.status_code==200 and result.content==b'\xff\xd8gallery image'
            assert result.headers['content-type']=='image/jpeg'
            head=await client.head('/assets/gallery/1/photo.jpg')
            assert head.status_code==200 and not head.content
            assert head.headers['content-length']==result.headers['content-length']
            for path in ['/assets/gallery/1/missing.jpg','/assets/gallery/1/private.json','/assets/gallery/%2e%2e/%2e%2e/outside.jpg','/assets/gallery/1/%5coutside.jpg','/assets/main.js']:
                missing=await client.get(path)
                assert missing.status_code==404 and 'location' not in missing.headers, path
    asyncio.run(check())
