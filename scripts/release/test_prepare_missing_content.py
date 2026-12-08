import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from services.modx_dump import ModxSite
from prepare_missing_content import legacy_modules,clean_source,merge_team

class MissingContentTests(unittest.TestCase):
    def test_only_known_ads_are_removed_and_unknown_modx_blocks_fail(self):
        self.assertEqual('<p>Keep</p>',clean_source('<p>Keep</p>[[$yandexAds_adder? &num=2]]',None))
        with self.assertRaises(ValueError):clean_source('<p>Keep</p>[[$valuable-content]]',None)
        with self.assertRaises(ValueError):clean_source('&#91;&#91;$valuable-content&#93;&#93;',None)

    def test_tables_order_anchors_and_hidden_modules(self):
        site=ModxSite(resources={42:{'id':42,'content':''}},tv_values={42:{'config':'[{"MIGX_formname":"text","id":"intro","title":"Intro","content":"<p>Before</p>"},{"MIGX_formname":"table","id":"table","content":"<table><tr><td>Original</td></tr></table>"},{"MIGX_formname":"text","hide_section":"1","content":"Private"},{"MIGX_formname":"ad_250"}]'}})
        modules,audit=legacy_modules(site,42,None)
        self.assertEqual(2,len(modules))
        self.assertEqual('intro',modules[0]['data']['anchor_id'])
        self.assertIn('<table>',modules[1]['data']['content'])
        self.assertNotIn('Private',str(modules))
        self.assertEqual(modules,legacy_modules(site,42,None)[0])
        self.assertEqual(2,len(audit))

    def test_existing_editorial_fields_modules_and_status_survive(self):
        current={'_id':'x','id':'x','status':'draft','name':'Keep','facts':{'Город':'Москва','Капитан':'','Год основания':'—'},'modules':[{'id':'editorial','type':'text_block','data':{'content':'Keep'}}],'primary_tag':'Keep','old_urls':[]}
        imported={'old_id':42,'old_urls':['/old.html'],'name':'Overwrite','status':'published','facts':{'Город':'Other','Капитан':'Source','Год основания':'2021'},'modules':[{'id':'source','type':'text_block','data':{'content':'Source'}}],'primary_tag':'Overwrite'}
        result=merge_team(current,imported)
        self.assertEqual('Москва',result['facts']['Город'])
        self.assertEqual('Source',result['facts']['Капитан'])
        self.assertEqual('—',result['facts']['Год основания'])
        self.assertEqual('draft',result['status'])
        self.assertEqual('Keep',result['primary_tag'])
        self.assertEqual('Keep',result['name'])
        self.assertEqual(2,len(result['modules']))
        self.assertEqual(result,merge_team(result,imported))

if __name__=='__main__':unittest.main()
