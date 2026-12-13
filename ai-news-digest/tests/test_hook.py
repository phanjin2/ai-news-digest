import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import _path
from ai_news import check
from test_check import make_fetched, make_result

SESSION = "sess-1"


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "root")
        self.data = os.path.join(self.tmp, "data")
        self.out_dir = os.path.join(self.tmp, "reports")
        self.sdir = os.path.join(self.root, SESSION)
        os.makedirs(self.sdir)
        self.env = mock.patch.dict(os.environ, {"AI_NEWS_TMP_ROOT": self.root})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def write(self, name, data):
        with open(os.path.join(self.sdir, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def prepare(self, result, output="chat"):
        self.write("fetched.json", make_fetched())
        if result is not None:
            self.write("result.json", result)
        self.write("pending.json", {"session": SESSION, "data_dir": self.data,
                                    "options": {"output": output, "out_dir": self.out_dir}})

    def hook(self, active=False, session=SESSION):
        stdin = io.StringIO(json.dumps({"session_id": session, "stop_hook_active": active,
                                        "hook_event_name": "Stop"}))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", stdin), redirect_stdout(out), redirect_stderr(err):
            code = check.main(["--hook"])
        return code, out.getvalue(), err.getvalue()

    def records(self):
        d = os.path.join(self.data, "records")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def pending_exists(self):
        return os.path.exists(os.path.join(self.sdir, "pending.json"))

    def test_hook_ignores_other_session(self):
        code, out, err = self.hook(session="other")
        self.assertEqual((code, out, err), (0, "", ""))

    def test_hook_ignores_bad_stdin(self):
        with mock.patch("sys.stdin", io.StringIO("not json")), redirect_stderr(io.StringIO()):
            self.assertEqual(check.main(["--hook"]), 0)
        code, _, _ = self.hook(session="../x")
        self.assertEqual(code, 0)

    def test_hook_first_fail_blocks(self):
        r = make_result()
        r["items"].pop(0)
        self.prepare(r)
        code, _, err = self.hook(active=False)
        self.assertEqual(code, 2)
        self.assertIn("빠진 항목", err)
        self.assertIn("v2.1.346", err)
        self.assertTrue(self.pending_exists())
        self.assertEqual(self.records(), [])

    def test_hook_missing_result_blocks(self):
        self.prepare(None)
        code, _, err = self.hook(active=False)
        self.assertEqual(code, 2)
        self.assertIn("result.json", err)

    def test_hook_second_fail_gives_up(self):
        r = make_result()
        r["items"].pop(0)
        self.prepare(r)
        code, _, err = self.hook(active=True)
        self.assertEqual(code, 0)
        self.assertIn("확정하지 않고", err)
        self.assertEqual(self.records(), [])
        self.assertFalse(self.pending_exists())

    def test_hook_pass_finalizes(self):
        self.prepare(make_result())
        code, out, _ = self.hook()
        self.assertEqual(code, 0)
        recs = self.records()
        self.assertEqual(len(recs), 2)
        stamp = recs[0].split(".")[0]
        self.assertRegex(stamp, r"^\d{8}T\d{6}Z$")
        self.assertEqual(recs, [f"{stamp}.fetched.json", f"{stamp}.json"])
        self.assertFalse(self.pending_exists())
        self.assertFalse(os.path.exists(self.out_dir))
        with open(os.path.join(self.data, "records", f"{stamp}.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), make_result())

    def test_hook_pass_output_file_copies_to_out_dir(self):
        self.prepare(make_result(), output="file")
        code, out, _ = self.hook()
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(self.out_dir)), self.records())
        self.assertIn(self.out_dir, out)

    def test_session_mode_checks_only(self):
        r = make_result()
        r["items"].pop(0)
        self.prepare(r)
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(check.main(["--session", SESSION]), 1)
        self.assertIn("빠진 항목", err.getvalue())
        self.prepare(make_result())
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(check.main(["--session", SESSION]), 0)
        self.assertTrue(self.pending_exists())
        self.assertEqual(self.records(), [])


class HooksJsonTest(unittest.TestCase):
    def test_hooks_json_quotes_root(self):
        with open(os.path.join(_path.PLUGIN_ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            data = json.load(f)
        cmds = [h["command"] for g in data["hooks"]["Stop"] for h in g["hooks"]]
        self.assertEqual(cmds, ['"${CLAUDE_PLUGIN_ROOT}/bin/ai-news-check" --hook'])

    def test_bin_is_executable_and_runs(self):
        path = os.path.join(_path.PLUGIN_ROOT, "bin", "ai-news-check")
        self.assertTrue(os.access(path, os.X_OK))
        p = subprocess.run([sys.executable, path, "--hook"], input='{"session_id": "none-such"}',
                           capture_output=True, text=True,
                           env={**os.environ, "AI_NEWS_TMP_ROOT": tempfile.mkdtemp()})
        self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
