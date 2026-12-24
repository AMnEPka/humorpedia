"""Shared review ownership uses the same conditional writes for web and Telegram."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from test_telegram_editorial import DB, original, domain, FakeImports, HTTPException, TITLE, BODY
from services import review_claims as claims


class ReviewClaimTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        item = original()
        item.update(telegram_draft=True, revision=2)
        item['telegram_original'] = deepcopy(item['payload'])
        item['payload'].update(title=TITLE, content=domain._html(BODY), excerpt='')
        self.db = DB(item)
        self.db.users.rows = [{'_id': 'one', 'username': 'Первый'}, {'_id': 'two', 'username': 'Второй'}]
        self.imports = FakeImports()
        self.stub = patch.object(domain, '_imports', return_value=self.imports)
        self.stub.start()

    def tearDown(self):
        self.stub.stop()

    async def error(self, operation):
        with self.assertRaises(HTTPException) as caught:
            await operation
        self.assertEqual(caught.exception.status_code, 409)

    def row(self):
        return self.db.editorial_imports.rows[0]

    async def take(self, actor='one'):
        return await claims.claim(self.db, 'source-item', 2, actor)

    async def test_first_wins_other_sees_name_and_reads_do_not_renew(self):
        item = await self.take()
        holder = item['review_claim']
        self.assertEqual(holder['actor'], 'one')
        self.assertEqual(holder['name'], 'Первый')
        self.assertEqual(len(holder['id']), 24)
        self.assertEqual(item['revision'], 2)
        writes = list(self.db.writes)
        self.assertEqual(claims.active(item), holder)
        self.assertTrue(claims.present(item, 'one')['review_mine'])
        self.assertFalse(claims.present(item, 'two')['review_mine'])
        self.assertEqual(self.db.writes, writes)
        with self.assertRaises(HTTPException) as caught:
            await self.take('two')
        self.assertIn('Первый', str(caught.exception.detail))
        self.assertEqual(self.row()['review_claim'], holder)

    async def test_claim_and_touch_keep_identity_until_release_or_expiry(self):
        first = await self.take()
        identity = first['review_claim']['id']
        repeated = await self.take()
        self.assertEqual(repeated['review_claim']['id'], identity)
        touched = await claims.touch(self.db, 'source-item', 2, 'one', claim_id=identity)
        self.assertGreaterEqual(touched['review_claim']['until'], first['review_claim']['until'])
        self.assertEqual(touched['revision'], 2)
        await self.error(claims.release(self.db, 'source-item', 2, 'two', claim_id=identity))
        released = await claims.release(self.db, 'source-item', 2, 'one', claim_id=identity)
        self.assertIsNone(claims.active(released))
        second = await self.take()
        self.assertNotEqual(second['review_claim']['id'], identity)
        await self.error(claims.touch(self.db, 'source-item', 2, 'one', claim_id=identity))
        await self.error(claims.release(self.db, 'source-item', 2, 'one', claim_id=identity))

    async def test_expiry_hides_owner_and_allows_a_new_claim(self):
        await self.take()
        self.row()['review_claim']['until'] = '2000-01-01T00:00:00+00:00'
        self.assertIsNone(claims.active(self.row()))
        self.assertIsNone(claims.present(self.row(), 'one')['review_claim'])
        await self.error(claims.touch(self.db, 'source-item', 2, 'one'))
        taken = await self.take('two')
        self.assertEqual(taken['review_claim']['actor'], 'two')

    async def test_changes_require_owner_and_current_claim_identity(self):
        await self.error(domain.revise(self.db, 'source-item', 2, 'title', 'Новый заголовок', 'one'))
        item = await self.take()
        token = item['review_claim']['id']
        await self.error(domain.revise(self.db, 'source-item', 2, 'title', 'Чужая правка', 'two', claim_id=token))
        await self.error(domain.revise(self.db, 'source-item', 2, 'title', 'Старая кнопка', 'one', claim_id='f' * 24))
        saved = await domain.revise(self.db, 'source-item', 2, 'title', 'Заголовок владельца', 'one', claim_id=token)
        self.assertEqual(saved['revision'], 3)
        self.assertEqual(saved['review_claim']['id'], token)
        self.assertGreaterEqual(saved['review_claim']['until'], item['review_claim']['until'])

    async def test_atomic_revise_cannot_write_after_release_and_reclaim(self):
        item = await self.take()
        def race(collection):
            collection.rows[0]['review_claim'] = {**item['review_claim'], 'actor': 'two', 'name': 'Второй', 'id': 'b' * 24}
        self.db.editorial_imports.hook = race
        await self.error(domain.revise(self.db, 'source-item', 2, 'title', 'Устаревшая правка', 'one', claim_id=item['review_claim']['id']))
        self.assertEqual(self.row()['payload']['title'], TITLE)
        self.assertEqual(self.row()['revision'], 2)
        self.assertEqual(self.row()['review_claim']['actor'], 'two')

    async def test_claim_cas_cannot_steal_a_concurrent_claim(self):
        def race(collection):
            collection.rows[0]['review_claim'] = {'actor': 'two', 'name': 'Второй', 'id': 'c' * 24,
                                                'until': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
        self.db.editorial_imports.hook = race
        await self.error(self.take())
        self.assertEqual(self.row()['review_claim']['actor'], 'two')

    async def test_release_cas_cannot_remove_a_new_same_actor_claim(self):
        item = await self.take()
        def race(collection):
            collection.rows[0]['review_claim']['id'] = 'd' * 24
        self.db.editorial_imports.hook = race
        await self.error(claims.release(self.db, 'source-item', 2, 'one', claim_id=item['review_claim']['id']))
        self.assertEqual(self.row()['review_claim']['id'], 'd' * 24)

    async def test_active_publication_cannot_be_released_or_taken_over(self):
        await self.take()
        self.row().update(status='publishing', lease_until=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat())
        await self.error(claims.release(self.db, 'source-item', 2, 'one'))
        self.row()['review_claim']['until'] = '2000-01-01T00:00:00+00:00'
        await self.error(self.take('two'))
        self.row()['lease_until'] = '2000-01-01T00:00:00+00:00'
        self.assertEqual((await self.take('two'))['review_claim']['actor'], 'two')

    async def test_closed_cards_cannot_be_touched_released_or_reclaimed(self):
        await self.take()
        for status in ('accepted', 'rejected'):
            self.row()['status'] = status
            self.assertIsNone(claims.active(self.row()))
            await self.error(claims.touch(self.db, 'source-item', 2, 'one'))
            await self.error(claims.release(self.db, 'source-item', 2, 'one'))
            await self.error(self.take())

    async def test_rejection_clears_claim_and_remains_idempotent(self):
        item = await self.take()
        rejected = await domain.reject(self.db, 'source-item', 2, 'one', claim_id=item['review_claim']['id'])
        self.assertNotIn('review_claim', rejected)
        self.assertEqual(await domain.reject(self.db, 'source-item', 2, 'one'), rejected)
        self.assertIsNone(claims.active(rejected))

    async def test_raw_import_is_not_subject_to_ownership(self):
        self.row().pop('telegram_draft')
        self.assertEqual(claims.guard(self.row(), 'one'), {})
        self.assertEqual(claims.renewal(self.row()), {})
        self.assertEqual(claims.present(self.row(), 'one'), self.row())


if __name__ == '__main__':
    unittest.main()
