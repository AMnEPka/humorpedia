"""No real user credentials, Telegram, Codex or SSH connections."""
import io
import json
import sys
import unittest
from unittest.mock import Mock, patch

import connect
import desktop


class Setup(unittest.TestCase):
    def test_validate_remote_programs_are_python(self):
        compile(connect.PAIR, "<private link>", "exec")
        compile(connect.INSTALL, "<unit installer>", "exec")

    def test_connection_secret_is_only_on_stdin(self):
        host=Mock()
        host.run.return_value=b'{"status":"ready","bot":123,"username":"testbot"}'
        secret="123456789:"+"x"*35
        with patch.object(connect,"Server",return_value=host):
            response=connect.remote(connect.PAIR,{"token":secret})
        self.assertEqual(response["bot"],123)
        cmd,data=host.run.call_args.args
        self.assertNotIn(secret,repr(cmd))
        self.assertEqual(json.loads(data)["token"],secret)

    def test_no_token_in_terminal_output_and_use_a_one_time_challenge(self):
        secret="123456789:"+"x"*35
        reader=Mock(return_value=secret)
        stdout=io.StringIO()
        stdout.isatty=lambda:True
        stdin=Mock()
        stdin.isatty.return_value=True
        with patch.object(sys,"stdout",stdout), patch.object(sys,"stdin",stdin), \
                patch.object(connect.getpass,"getpass",reader), patch("builtins.input",return_value="owner@example.invalid"), \
                patch.object(connect,"remote",side_effect=[{"bot":321,"username":"examplebot"},{"online":True}]) as remote:
            connect.connect()
        self.assertNotIn(secret,stdout.getvalue())
        self.assertEqual(remote.call_count,2)
        request=remote.call_args.args[1]
        self.assertGreaterEqual(len(request["code"]),16)
        self.assertIn("?start="+request["code"],stdout.getvalue())

    def test_no_input_over_pipe(self):
        with patch.object(sys,"stdin",io.StringIO("secret")),patch.object(connect,"remote") as remote:
            with self.assertRaises(ValueError):
                connect.connect()
        remote.assert_not_called()

    def test_handoff_does_not_convey_lease_to_model_or_approve(self):
        job={"id":"id","lease":"private-lease","source":{"title":"subject","body":"text",
              "source":"zhaba","published_at":""}}
        response={"decision":"draft","body":"Test body","title":"Headline","reason":"test"}
        with patch.object(desktop,"call",side_effect=[{"status":"claimed","job":job},
                {"status":"ready"},{"status":"empty"}]) as call, \
                patch.object(desktop.writer,"compose",return_value=response) as write:
            self.assertEqual(desktop.process()["drafts"],1)
        write.assert_called_once_with(job["source"])
        self.assertEqual([c.args[0]["action"] for c in call.call_args_list],["claim","draft","claim"])
        self.assertNotIn("reason",call.call_args_list[1].args[0])

    def test_digest_and_category_use_one_lease_each(self):
        job = {"id": "d", "lease": "lease", "source": {"source": "zhaba"}}
        items = [{"show": name, "title": "Выпуск " + name, "body": "Сюжет"} for name in ("Часы", "Игра")]
        draft = {"decision": "digest", "items": items, "reason": "private"}
        skip = {"decision": "skip", "category": "joke", "reason": "private"}
        replies = [{"status": "claimed", "job": job}, {"status": "ready", "count": 2},
                   {"status": "claimed", "job": {**job, "id": "j"}}, {"status": "skipped"}, {"status": "empty"}]
        with patch.object(desktop, "call", side_effect=replies) as send, \
                patch.object(desktop.writer, "compose", side_effect=[draft, skip]):
            report = desktop.process()
        self.assertEqual((report["drafts"], report["skipped"], report["errors"]), (2, 1, 0))
        self.assertEqual(send.call_args_list[1].args[0], {"action": "digest", "items": items, "id": "d", "lease": "lease"})
        self.assertEqual(send.call_args_list[3].args[0], {"action": "skip", "category": "joke", "id": "j", "lease": "lease"})

    def test_local_failure_is_recorded_without_sending_exception_or_leaking_text(self):
        job={"id":"id","lease":"lease","source":{"body":"sample"}}
        with patch.object(desktop,"call",side_effect=[{"status":"claimed","job":job},
                {"status":"error"},{"status":"empty"}]) as send, \
                patch.object(desktop.writer,"compose",side_effect=ValueError("private error")):
            self.assertEqual(desktop.process()["errors"],1)
        self.assertEqual(send.call_args_list[1].args[0],{"id":"id","lease":"lease","action":"error"})


if __name__=="__main__":
    unittest.main()
