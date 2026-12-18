"""All Git/GitHub/SSH calls are mocked. No network or Git writes."""
from copy import deepcopy
from contextlib import contextmanager, redirect_stdout
import io
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
HELPERS = HERE if (HERE / "daily_publish.py").exists() else Path.home() / "humorpedia-unified/scripts/release"
sys.path.insert(0, str(HELPERS))
spec = importlib.util.spec_from_file_location("stage_candidate_under_test", HERE / "stage_candidate.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
REAL_GH = stage.pack.gh

HEAD, BASE, TREE, MERGE, OLD = (letter * 40 for letter in "abcde")
CI, ACTUAL = "1" * 64, "2" * 64
REPO = Path.cwd().resolve()


def pr():
    return {"number": 72, "state": "open", "draft": False, "merged": False,
            "head": {"sha": HEAD, "ref": "codex/pr-example", "repo": {"full_name": stage.pack.REPO, "fork": False}},
            "base": {"sha": BASE, "ref": "main", "repo": {"full_name": stage.pack.REPO}}, "merge_commit_sha": MERGE}


class StageTests(unittest.TestCase):
    def git(self, repo, *args):
        self.git_calls.append(args)
        if args == ("rev-parse", "--show-toplevel"):
            return str(REPO).encode()
        if args[0] == "status":
            return self.dirty
        if args[0] == "symbolic-ref":
            return b"codex/pr-example"
        if args[0] == "remote":
            return stage.pack.REMOTE.encode()
        if args == ("rev-parse", "refs/remotes/origin/main"):
            return BASE.encode()
        if args == ("rev-parse", "HEAD"):
            return HEAD.encode()
        if args == ("rev-parse", HEAD + "^{tree}"):
            return TREE.encode()
        if args[0] == "merge-base":
            self.assertEqual(args[2:], (BASE, HEAD))
            return b""
        if args[0] == "diff":
            return self.paths
        self.fail("Unexpected Git invocation: " + repr(args))

    def gh(self, path):
        self.gh_calls.append(path)
        if path.endswith("/pulls/72"):
            return deepcopy(self.pull)
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": self.main}}
        if path.endswith("/git/commits/" + MERGE):
            return {"tree": {"sha": self.merge_tree}, "parents": [{"sha": BASE}, {"sha": HEAD}]}
        if "/actions/workflows/" in path:
            return {"workflow_runs": deepcopy(self.runs)}
        if "/actions/runs/" in path:
            return {"artifacts": deepcopy(self.artifacts)}
        self.fail("Unexpected GitHub call: " + path)

    def setUp(self):
        self.git_calls, self.gh_calls = [], []
        self.dirty, self.paths = b"", b"frontend/src/public/pages/HomePage.jsx\0"
        self.pull, self.main, self.merge_tree = pr(), BASE, TREE
        self.runs = [{"id": 100, "run_number": 20, "run_attempt": 1, "path": ".github/workflows/tests.yml", "event": "pull_request",
                      "head_sha": HEAD, "status": "completed", "conclusion": "success", "pull_requests": [{"number": 72}],
                      "head_repository": {"full_name": stage.pack.REPO}}]
        self.artifacts = [{"id": 300, "name": "frontend-browser-build", "expired": False, "size_in_bytes": 100,
                           "digest": "sha256:" + "3" * 64, "workflow_run": {"id": 100, "head_sha": HEAD}}]
        self.patches = [patch.object(stage, "git", side_effect=self.git), patch.object(stage.pack, "gh", side_effect=self.gh)]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()

    def test_clean_attached_nonfork_head_on_current_main(self):
        self.assertEqual(stage.identities(REPO, 72), (HEAD, BASE, TREE))
        self.assertIn(("merge-base", "--is-ancestor", BASE, HEAD), self.git_calls)
        self.assertFalse(any(args[0] in {"fetch", "checkout", "reset", "merge", "commit", "push"} for args in self.git_calls))

    def test_dirty_fork_closed_wrong_base_or_stale_main_rejected(self):
        self.dirty = b" M frontend/src/example.jsx\n"
        with self.assertRaises(ValueError):
            stage.identities(REPO, 72)
        self.dirty = b""
        mutations = [lambda p: p["head"]["repo"].update(fork=True), lambda p: p.update(state="closed"),
                     lambda p: p["base"].update(ref="other"),
                     lambda p: p["head"].update(sha=OLD)]
        for mutate in mutations:
            self.pull = pr()
            mutate(self.pull)
            with self.subTest(pr=self.pull), self.assertRaises(ValueError):
                stage.identities(REPO, 72)
        self.pull, self.main = pr(), OLD
        with self.assertRaises(ValueError):
            stage.identities(REPO, 72)

    def test_draft_pr_can_be_tested_without_publishing_or_marking_ready(self):
        self.pull["draft"] = True
        self.assertEqual(stage.identities(REPO, 72), (HEAD, BASE, TREE))

    def test_merge_tree_and_runtime_paths_are_not_weakened_for_rebase(self):
        self.merge_tree = OLD
        with self.assertRaises(ValueError):
            stage.identities(REPO, 72)
        self.merge_tree = TREE
        for path in ("backend/server.py", "backend/services/competitions.py", "backend/requirements.txt", "frontend/public/config.js", "docker-compose.yml"):
            self.paths = path.encode() + b"\0"
            with self.subTest(path=path), self.assertRaises(ValueError):
                stage.scope(REPO, OLD, HEAD)
        self.paths = b"frontend/src/updated.jsx\0"
        stage.scope(REPO, OLD, HEAD)
        self.assertNotIn(("merge-base", "--is-ancestor", OLD, HEAD), self.git_calls)

    def test_artifact_digest_checked_by_shared_unzip_and_exact_run(self):
        files = {"example": b"payload"}
        with patch.object(stage.pack, "command", return_value=b"zip") as command, patch.object(stage.source, "unzip", return_value=files) as unzip:
            actual, ci = stage.artifact(72, HEAD)
        self.assertEqual(actual, files)
        self.assertEqual(ci["run"], 100)
        unzip.assert_called_once_with(b"zip", self.artifacts[0]["digest"])
        command.assert_called_once_with("gh", "api", stage.pack.GH_PATH + "/actions/artifacts/300/zip")

    def test_real_github_helper_adds_repository_prefix_exactly_once(self):
        requests = []
        def command(*args, **kwargs):
            self.assertEqual(args[:2], ("gh", "api"))
            endpoint = args[2]
            self.assertTrue(endpoint.startswith(stage.pack.GH_PATH + "/"))
            self.assertEqual(endpoint.count(stage.pack.GH_PATH), 1)
            requests.append(endpoint)
            if endpoint.endswith("/actions/artifacts/300/zip"):
                return b"zip"
            return json.dumps(self.gh(endpoint)).encode()
        with patch.object(stage.pack, "gh", REAL_GH), patch.object(stage.pack, "command", side_effect=command), \
             patch.object(stage.source, "unzip", return_value={}):
            self.assertEqual(stage.identities(REPO, 72), (HEAD, BASE, TREE))
            stage.artifact(72, HEAD)
        self.assertEqual(len(requests), 6)

    def test_real_server_transports_binary_stdin_using_stage_only(self):
        seen = []
        def remote(command, data=None):
            seen.append((command, data))
            return b'{"ok":true}'
        with patch.object(stage.pack, "load_from", return_value=SimpleNamespace(remote=remote)) as loader:
            server = stage.pack.Server(REPO, True)
            body = b'{"request":"test"}\n\x00\xffarchive'
            self.assertEqual(server.run(["python3", "-c", "print('trusted')"], body), b'{"ok":true}')
        self.assertIn("vps-acceptance-20261207", str(loader.call_args.args[0]))
        self.assertEqual(seen[0][1], body)
        self.assertTrue(server.stage)
        self.assertEqual(server.site, stage.pack.STAGE_SITE)

    def test_real_prepare_bytes_preserves_config_and_binds_both_release_hashes(self):
        def build(label):
            files = {"index.html": ("<html>" + label + "</html>").encode(), "config.js": label.encode()}
            hashes = {key: stage.pack.sha256(value) for key, value in files.items()}
            manifest = {"schema_version": 1, "files": hashes, "release_id": stage.pack.canonical(hashes)}
            return {**files, stage.pack.MANIFEST: json.dumps(manifest).encode()}
        previous, frontend = build("current"), build("candidate")
        original = stage.pack.verified_build(frontend)["release_id"]
        before = {"backend/routes/news.py": b"old"}
        contents = {"backend/routes/news.py": b"new"}
        hashes = {key: stage.pack.sha256(value) for key, value in before.items()}
        active = {"git": OLD, "backend_files": hashes, "backend_lf_files": hashes,
                  "release": stage.pack.verified_build(previous)["release_id"],
                  "previous_gateway": "4" * 64, "previous_analytics": "5" * 64}
        ci = {"head_sha": HEAD, "run": 100, "repository": stage.pack.REPO, "conclusion": "success"}
        metadata, payload = stage.source.prepare_bytes(active, before, contents, frontend, previous, ci)
        self.assertEqual(metadata["git"], HEAD)
        self.assertEqual(metadata["base"], OLD)
        self.assertEqual(metadata["ci_release"], original)
        self.assertEqual(metadata["release"], stage.pack.verified_build(frontend)["release_id"])
        self.assertEqual(frontend["config.js"], previous["config.js"])
        self.assertEqual(metadata["package_sha"], stage.pack.sha256(payload))

    def test_newer_failed_attempt_blocks_older_success(self):
        failed = {**self.runs[0], "id": 101, "run_attempt": 2, "conclusion": "failure"}
        self.runs.append(failed)
        with self.assertRaises(ValueError):
            stage.artifact(72, HEAD)

    def test_artifact_for_another_head_or_run_never_downloaded(self):
        self.artifacts[0]["workflow_run"]["head_sha"] = OLD
        with patch.object(stage.pack, "command") as command, self.assertRaises(ValueError):
            stage.artifact(72, HEAD)
        command.assert_not_called()
        self.artifacts[0]["workflow_run"] = {"head_sha": HEAD, "id": 999}
        with patch.object(stage.pack, "command") as command, self.assertRaises(ValueError):
            stage.artifact(72, HEAD)
        command.assert_not_called()

    def exercise_stage(self, active_head=OLD, changed_identity=False, tamper=False):
        calls = []
        active = {"git": active_head}
        meta = {"git": HEAD, "release": ACTUAL}
        ci = {"run": 100, "head_sha": HEAD}
        def remote(args, data):
            self.assertEqual(args, ["python3", "-c", stage.REMOTE])
            self.assertIsInstance(data, bytes)
            header, payload = data.split(b"\n", 1)
            request = json.loads(header)
            self.assertEqual(payload, b"" if active_head == HEAD else b"archive")
            self.assertEqual(request["site"], "/opt/humorpedia-test-20261207")
            calls.append(request)
            tested = {**request["attestation"], "release": "9" * 64 if tamper else ACTUAL}
            return json.dumps({"status": "verified", "tested": tested}).encode()
        server = type("FakeServer", (), {"stage": True, "site": stage.pack.STAGE_SITE, "url": "https://77.105.139.231",
                                         "inventory": lambda self: active, "run": lambda self, args, data: remote(args, data)})()
        identities = [(HEAD, BASE, TREE), (OLD if changed_identity else HEAD, BASE, TREE)]
        with patch.object(stage, "identities", side_effect=identities), patch.object(stage, "artifact", return_value=({}, ci)), \
             patch.object(stage.pack, "verified_build", return_value={"release_id": CI}), \
             patch.object(stage.pack, "Server", return_value=server) as factory, \
             patch.object(stage.pack, "backend_source", return_value={}), patch.object(stage.pack, "previous_build", return_value={}), \
             patch.object(stage.source, "prepare_bytes", return_value=(meta, b"archive")) as prepare:
            if changed_identity or tamper:
                with self.assertRaises(ValueError):
                    stage.stage(72, REPO)
            else:
                result = stage.stage(72, REPO)
                self.assertEqual(result["status"], "verified")
            factory.assert_called_once_with(REPO, True)
            if active_head == HEAD:
                prepare.assert_not_called()
        return calls

    def test_stage_uses_only_pinned_stage_and_binary_stdin(self):
        [request] = self.exercise_stage()
        self.assertEqual(request["mode"], "apply")
        self.assertEqual(request["attestation"], {"git": HEAD, "tree": TREE, "ci_release": CI, "pr": 72, "run": 100})

    def test_already_active_version_only_requests_state_and_receipt(self):
        [request] = self.exercise_stage(active_head=HEAD)
        self.assertEqual(request["mode"], "verify")
        self.assertNotIn("metadata", request)

    def test_identity_race_prevents_ssh_delivery_and_bad_receipt_is_rejected(self):
        self.assertEqual(self.exercise_stage(changed_identity=True), [])
        self.exercise_stage(tamper=True)

    def test_remote_program_compiles_and_has_no_shell_or_production_fallback(self):
        compile(stage.REMOTE, "trusted-stage-remote", "exec")
        self.assertNotIn("shell=True", stage.REMOTE)
        self.assertNotIn("Server(", stage.REMOTE)
        self.assertIn("with release_lock(WORK)", stage.REMOTE)
        self.assertIn("512*1024*1024", stage.REMOTE)
        self.assertIn('call(metadata,work,"state")', stage.REMOTE)
        self.assertIn('tested/(head+".json")', stage.REMOTE)

    def test_remote_phases_lock_space_and_immutable_test_receipt_with_local_stubs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            work, site = root / "work", root / "site"
            work.mkdir()
            site.mkdir()
            phases, locks = [], []
            @contextmanager
            def lock(path):
                locks.append(path)
                yield
            payload = b"archive"
            att = {"git": HEAD, "tree": TREE, "ci_release": CI, "pr": 72, "run": 100}
            meta = {"git": HEAD, "ci": {"head_sha": HEAD, "run": 100}, "ci_release": CI,
                    "release": ACTUAL, "package_bytes": len(payload), "package_sha": stage.pack.sha256(payload)}
            request = {"site": str(site), "work": str(work), "url": "https://77.105.139.231", "checkpoint": BASE,
                       "attestation": att, "mode": "apply", "metadata": meta}
            program = stage.REMOTE.replace("/var/lib/humorpedia-daily-release", json.dumps(str(work))[1:-1]).replace("/opt/humorpedia-test-20261207", json.dumps(str(site))[1:-1])
            def run(args, **kwargs):
                phases.append(args[-1])
                self.assertNotIn("shell", kwargs)
                self.assertIn(str(work / "pr-candidates/pr-72"), args)
                result = {"git": HEAD, "release": ACTUAL, "database_media_commands": False}
                return SimpleNamespace(returncode=0, stdout=json.dumps(result).encode(), stderr=b"")
            helpers = SimpleNamespace(release_lock=lock, private_directory=lambda p: self.assertFalse(p.is_symlink()),
                                      private_json=lambda p: json.loads(p.read_bytes()))
            modules = {"daily_release": helpers, "daily_switch": SimpleNamespace(validate_metadata=lambda m: m)}
            def execute(request, body=b"", free=2 * 1024**3):
                stdin = SimpleNamespace(buffer=io.BytesIO(json.dumps(request).encode() + b"\n" + body))
                output = io.StringIO()
                with patch.dict(sys.modules, modules), patch.object(sys, "stdin", stdin), patch.object(sys, "path", list(sys.path)), \
                     patch("subprocess.run", side_effect=run), patch("shutil.disk_usage", return_value=SimpleNamespace(free=free)), redirect_stdout(output):
                    exec(compile(program, "trusted-remote-test", "exec"), {})
                return json.loads(output.getvalue())
            with self.assertRaises(ValueError):
                execute(request, payload, free=512 * 1024**2)
            self.assertEqual(phases, [])
            result = execute(request, payload)
            self.assertEqual(phases, ["prepare", "activate", "state"])
            expected = {**att, "release": ACTUAL}
            receipt = work / "tested" / (HEAD + ".json")
            self.assertEqual(json.loads(receipt.read_bytes()), expected)
            request["mode"] = "verify"
            execute(request)
            self.assertEqual(phases[-1], "state")
            self.assertEqual(phases.count("activate"), 1)
            self.assertEqual(result["tested"], expected)
            receipt.write_text(json.dumps({**expected, "tree": OLD}))
            with self.assertRaises(ValueError):
                execute(request)


if __name__ == "__main__":
    unittest.main()
