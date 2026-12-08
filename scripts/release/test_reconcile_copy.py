import copy
import unittest
from reconcile_copy import reconcile, rollback, normalized, strict_hash


def row(kind, document):
    return {'kind': kind, 'document': document}


class ReconcileTests(unittest.TestCase):
    def test_preserves_full_document_and_private_collections(self):
        base=[row('people', {'_id':'p','modules':[{'text':'old'}]})]
        accepted=[row('people', {'_id':'p','modules':[{'text':'fixed'}]})]
        current=[row('people', {'_id':'p','modules':[{'text':'old'}],'editorial':'keep'}),row('users',{'_id':'u','private':'keep'})]
        result, changes, conflicts=reconcile(base,accepted,current)
        self.assertEqual([],conflicts)
        self.assertEqual('keep',result[0]['document']['editorial'])
        self.assertEqual(current[1],result[1])
        self.assertEqual(current,rollback(result,changes))
        self.assertEqual([],reconcile(base,accepted,result)[1])

    def test_concurrent_edit_is_conflict_and_no_overwrite(self):
        base=[row('news',{'_id':'n','content':'old'})]
        accepted=[row('news',{'_id':'n','content':'fixed'})]
        current=[row('news',{'_id':'n','content':'editorial'})]
        result,changes,conflicts=reconcile(base,accepted,current)
        self.assertEqual(current,result)
        self.assertEqual([],changes)
        self.assertEqual('content',conflicts[0]['field'])

    def test_bson_numeric_encodings_compare_equal(self):
        self.assertEqual(normalized({'n':{'$numberInt':'4'}}),normalized({'n':4}))

    def test_insert_identity_guard_and_rollback(self):
        added=row('kvn',{'_id':'x','id':'x','old_id':42,'title':'source'})
        result,changes,conflicts=reconcile([], [added], [])
        self.assertEqual([added],result)
        self.assertEqual([],rollback(result,changes))
        modified=copy.deepcopy(result);modified[0]['document']['title']='editorial'
        with self.assertRaises(ValueError):rollback(modified,changes)
        self.assertEqual([],reconcile([], [added], result)[1])
        with self.assertRaises(ValueError):reconcile([], [row('kvn',{'_id':'x','id':'y'})],[])

    def test_missing_projection_field_does_not_remove_current_content(self):
        current=[row('teams',{'_id':'x','poster':'original','unknown':'keep'})]
        result,changes,conflicts=reconcile([row('teams',{'_id':'x'})],[row('teams',{'_id':'x','poster':None})],current)
        self.assertEqual(current,result)
        self.assertEqual([],changes)
        self.assertEqual([],conflicts)

    def test_exact_demo_exclusion_only_and_rollback(self):
        current=[row('news',{'_id':'demo-related-news-01'}),row('news',{'_id':'demo-related-news-11'}),row('articles',{'_id':'demo-related-news-02'})]
        result,changes,conflicts=reconcile([],[],current,exclude_demo=True)
        self.assertEqual(current[1:],result)
        self.assertEqual(current,rollback(result,changes))

    def test_projection_missing_entity_never_resurrected(self):
        base=[row('people',{'_id':'gone','content':'old'})]
        accepted=[row('people',{'_id':'gone','content':'fixed'})]
        result,changes,conflicts=reconcile(base,accepted,[])
        self.assertEqual([],result)
        self.assertEqual([],changes)
        self.assertEqual('missing_current',conflicts[0]['reason'])

    def test_remote_to_recovered_local_url_keeps_identity(self):
        current=[row('teams',{'_id':'x','logo':{'url':'https://humorpedia.ru/images/x.jpg','caption':'keep'}})]
        accepted=[row('teams',{'_id':'x','logo':{'url':'/media/imported/images/x.jpg','caption':'keep'}})]
        result,changes,conflicts=reconcile([row('teams',{'_id':'x'})],accepted,current)
        self.assertEqual(accepted,result)
        self.assertEqual([],conflicts)

    def test_demo_business_id_does_not_authorize_deletion(self):
        current=[row('news',{'_id':'real-news','id':'demo-related-news-01'})]
        self.assertEqual(current,reconcile([],[],current,exclude_demo=True)[0])

    def test_rollback_rejects_different_bson_integer_type(self):
        before=[row('news',{'_id':'n','count':{'$numberInt':'1'},'content':'old'})]
        accepted=[row('news',{'_id':'n','count':{'$numberInt':'1'},'content':'fixed'})]
        result,changes,_=reconcile(before,accepted,before)
        result[0]['document']['count']={'$numberLong':'1'}
        with self.assertRaises(ValueError):rollback(result,changes)

    def test_guarded_resolution_is_atomic_and_repeatable(self):
        before=row('memberships',{'_id':'m','person_id':'wrong','reviewed_by':'real-editor'})
        after=row('memberships',{'_id':'m','person_id':None,'reviewed_by':None,'provenance':'approved-migration'})
        policy={'kind':'memberships','id':'m','before_sha256':strict_hash(before),'after_sha256':strict_hash(after),'set':after['document']}
        result,changes,conflicts=reconcile([],[],[before],resolutions=[policy])
        self.assertEqual([after],result)
        self.assertEqual([],conflicts)
        self.assertEqual([before],rollback(result,changes))
        self.assertEqual([],reconcile([],[],result,resolutions=[policy])[1])
        altered=copy.deepcopy(before);altered['document']['reviewed_by']='another-editor'
        result,changes,conflicts=reconcile([],[],[altered],resolutions=[policy])
        self.assertEqual([altered],result)
        self.assertEqual([],changes)
        self.assertEqual('resolution_preimage_mismatch',conflicts[0]['reason'])

if __name__=='__main__':unittest.main()
