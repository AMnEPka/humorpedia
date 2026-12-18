"""Release tests run entirely offline with a temporary, isolated state directory."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

import daily_release as gate
import daily_publish as pack
import server_run as r
import server_content as content
import server_source as src
import server_backup as backup

A,B,H,T = (x*40 for x in "abcd")
TICKET = dict(git=B,tree=T,release="3"*64,ci_release="4"*64,pr=23,run=44)


class Morning(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.mock(r,"WORK",self.root)
        self.mock(r,"REPORTS",self.root/"reports")
        (self.root/"reports").mkdir()
        for module in (gate,backup,content):
            self.mock(module,"private_directory",return_value=None)
            self.mock(module,"private_json",side_effect=lambda path:json.loads(path.read_bytes()))

    def mock(self, obj, name, *args, **kwargs):
        task=patch.object(obj,name,*args,**kwargs)
        self.addCleanup(task.stop)
        return task.start()

    def test_missing_stage(self):
        self.mock(pack,"check_scope")
        self.mock(src,"git",side_effect=[H.encode(),(" ".join([A,B,T])).encode()])
        with self.assertRaises(FileNotFoundError):
            r.admissions(self.root,A,H)

    def test_wrong_merge_tree(self):
        self.mock(pack,"check_scope")
        self.mock(src,"git",side_effect=[H.encode(),(" ".join([A,B,H])).encode()])
        (self.root/"admitted").mkdir()
        r.atomic(self.root/"admitted"/(B+".json"),TICKET)
        with self.assertRaisesRegex(ValueError,"Merged tree"):
            r.admissions(self.root,A,H)

    def test_admission(self):
        self.mock(pack,"check_scope")
        self.mock(src,"git",side_effect=[H.encode(),(" ".join([A,B,T])).encode(),T.encode()])
        (self.root/"admitted").mkdir()
        r.atomic(self.root/"admitted"/(B+".json"),TICKET)
        self.assertEqual(r.admissions(self.root,A,H),[TICKET])

    def test_wrong_digest_even_for_zip(self):
        with self.assertRaisesRegex(ValueError,"digest"):
            src.unzip(b"x","0"*64)

    def test_private_attachments_never_published(self):
        for name in ("../index.html", "assets/secret.env", "assets/one.map", "backups/secret.js"):
            data=io.BytesIO()
            with zipfile.ZipFile(data,"w") as z:
                z.writestr(name,b"test")
            with self.assertRaises(ValueError):
                src.unzip(data.getvalue(),"sha256:"+content.sha(data.getvalue()))

    def test_noop_verifies_live_not_only_sha(self):
        self.mock(r,"inspect",return_value=(None,A,A,[],[]))
        self.mock(r,"live_check",side_effect=RuntimeError("backend mismatch"))
        with self.assertRaisesRegex(RuntimeError,"mismatch"):
            r.morning("activate")

    def test_missing_activation_cannot_be_green(self):
        self.mock(r,"inspect",return_value=(None,A,A,[],[]))
        self.mock(r,"live_check",return_value=T)
        with self.assertRaises(FileNotFoundError):
            r.morning("verify")

    def test_missing_backup_prevents_delivery(self):
        self.mock(r,"inspect",return_value=(None,A,H,[TICKET],[]))
        self.mock(backup,"capture",side_effect=ValueError("blocked"))
        send=self.mock(r,"deliver")
        with self.assertRaisesRegex(ValueError,"blocked"):
            r.morning("prepare")
        send.assert_not_called()

    def test_queue_rejects_changed_version(self):
        self.mock(r,"inspect",return_value=(None,A,H,[TICKET],[]))
        self.mock(backup,"capture",return_value={"git":A,"date_msk":r.day()})
        self.mock(src,"build",return_value=({},b"payload"))
        self.mock(r,"deliver")
        self.assertEqual(r.morning("prepare")["status"],"queued")
        r.inspect.return_value=(None,A,B,[TICKET],[])
        activate=self.mock(r,"rehearse_or_activate")
        with self.assertRaisesRegex(ValueError,"Queue changed"):
            r.morning("activate")
        activate.assert_not_called()

    def test_backup_corruption_prevents_delivery(self):
        point=self.root/"point"
        point.mkdir()
        (self.root/"ops").mkdir()
        r.atomic(self.root/"ops/release.json",{"git":A})
        for name in backup.FILES:
            (point/name).write_bytes(b"test")
        r.atomic(point/"manifest.json",{"schema":"vps-recovery-1","git":A,
                   "files":{n:backup.digest(point/n) for n in backup.FILES}})
        r.atomic(point/"receipt.json",{"schema":1,"status":"verified","git":A,"date_msk":r.day(),
                "finished_utc":r.now().isoformat(),"manifest_sha256":backup.digest(point/"manifest.json")})
        self.assertEqual(backup.verify(point,self.root,r.now())["git"],A)
        (point/backup.FILES[0]).write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError,"damaged"):
            backup.verify(point,self.root,r.now())

    def envelope(self):
        return {"package":{"target_db":"humorpedia","id":str(uuid.uuid4()),"media":[],
                "changes":[{"collection":"news","id":"1","slug":"one"}]},"commit":A,"files":{}}

    def test_idempotent_package_and_precondition(self):
        row=self.envelope()
        for _ in range(2):
            self.assertEqual(content.receive(self.root,row),"queued")
        with self.assertRaisesRegex(ValueError,"different Git"):
            content.check_batch(self.root,lambda x:False)
        row["package"]["changes"][0]["slug"]="changed"
        with self.assertRaisesRegex(ValueError,"different bytes"):
            content.receive(self.root,row)

    def test_overlap(self):
        for _ in range(2):
            content.receive(self.root,self.envelope())
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            content.check_batch(self.root,lambda x:True)

    def test_data_only_release_and_repeat(self):
        row=self.envelope()
        content.receive(self.root,row)
        self.mock(r,"inspect",side_effect=lambda:(None,A,A,[],content.check_batch(self.root,lambda x:x==A)))
        receipt={"git":A,"date_msk":r.day(),"verified_utc":"then"}
        self.mock(backup,"capture",return_value=receipt)
        self.mock(backup,"verify",return_value={**receipt,"verified_utc":"now"})
        self.mock(r,"live_check",return_value=T)
        call=self.mock(content,"execute")
        self.mock(r,"rehearse_or_activate",side_effect=AssertionError)
        self.assertEqual(r.morning("prepare")["status"],"queued")
        self.assertEqual(r.morning("activate")["status"],"deployed")
        self.assertEqual(content.receive(self.root,row),"already-verified")
        self.assertEqual(r.morning("activate")["status"],"unchanged")
        self.assertEqual([args.args[2] for args in call.call_args_list].count("apply"),1)

    def test_conflict_does_not_get_acknowledged(self):
        row=self.envelope()
        content.receive(self.root,row)
        batch=content.check_batch(self.root,lambda x:True)
        self.mock(content,"execute",side_effect=ValueError("conflict"))
        with self.assertRaisesRegex(ValueError,"conflict"):
            content.apply_batch(self.root,self.root,batch)
        self.assertTrue(batch[0][0].exists())
        self.assertEqual(list((self.root/"completed").iterdir()),[])


    def test_data_only_rejects_older_production(self):
        import promote
        from unittest.mock import Mock
        prod,stage=Mock(site="/opt/humorpedia"),Mock()
        prod.run.return_value=json.dumps({"git":A}).encode()
        stage.inventory.return_value={"git":B,"ready":True}
        self.mock(promote,"clean",return_value=B)
        self.mock(pack,"Server",side_effect=[stage,prod])
        self.mock(pack,"gh",return_value={"object":{"sha":B}})
        with self.assertRaisesRegex(ValueError,"matching active main"):
            promote.accept(None,self.root/"data.json")
        self.assertEqual(prod.run.call_count,1)

    def test_resume_after_code_and_partial_data(self):
        row=self.envelope()
        content.receive(self.root,row)
        pending=content.check_batch(self.root,lambda x:True)
        self.mock(r,"inspect",return_value=(None,H,H,[],pending))
        receipt={"git":A,"date_msk":r.day(),"verified_utc":"then"}
        plan={**r.stamp(A,H,[TICKET],pending),"backup":receipt}
        (self.root/"plans").mkdir()
        r.atomic(self.root/"plans"/(r.day()+".json"),plan)
        (self.root/H).mkdir()
        r.atomic(self.root/H/"receipt.json",{"previous_git":A,"release":T})
        self.mock(r,"live_check",return_value=T)
        self.mock(backup,"verify",return_value=receipt)
        self.mock(content,"execute")
        self.mock(r,"rehearse_or_activate",side_effect=AssertionError)
        self.assertEqual(r.morning("activate")["status"],"deployed")
        self.assertEqual(backup.verify.call_args.kwargs["previous"],A)


if __name__=="__main__":
    unittest.main()
