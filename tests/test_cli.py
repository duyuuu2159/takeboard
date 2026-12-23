from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from takeboard.cli import main


class CommandLine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.show = self.root / "episode.json"
        code, _, _ = self.call("--sample", "-o", self.show)
        self.assertEqual(code, 0)

    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        return code, out.getvalue(), err.getvalue()

    def test_template_and_demo_are_equivalent(self):
        a = self.call(self.show, "--through", "live=19:48")
        b = self.call("--demo", "--actual", "live=08:00")
        self.assertEqual(a, b)
        self.assertEqual((a[0], a[2]), (0, ""))
        self.assertIn("05:15", a[1])
        self.assertIn("19:48:45", a[1])

    def test_chinese_help_is_complete_and_exits_without_a_report(self):
        code, out, err = self.call("--help-zh")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("用法：takeboard", out)
        self.assertIn("--actual ID=MM:SS", out)
        self.assertIn("--force", out)
        self.assertIn("退出码：0 按时完成", out)

    def test_suffix_detection_and_cli_override(self):
        for ext, prefix in (("json", "{"), ("csv", "show,ok"), ("html", "<!doctype html>"),
                            ("HTM", "<!doctype html>"), ("txt", "Night Ferry")):
            path = self.root / ("report." + ext)
            self.assertEqual(self.call(self.show, "-o", path), (0, "", ""))
            self.assertTrue(path.read_text(encoding="utf-8").startswith(prefix))
        self.assertEqual(self.call("--demo", "-f", "json", "-o", self.root / "foo.dat")[0], 0)

    def test_conflict_is_nonzero_but_report_is_written(self):
        target = self.root / "output.json"
        code, out, err = self.call(self.show, "--through", "live=19:49", "-o", target)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Late 晚点 00:15", err)
        report = json.loads(target.read_text(encoding="utf-8"))
        self.assertFalse(report["ok"])
        self.assertEqual(report["finish"], "20:00:00")
        self.assertEqual(report["windows"][1]["miss"], 15)

    def test_exact_last_stop_and_one_second_past(self):
        self.assertEqual(self.call(self.show, "--through", "live=19:48:45")[0], 0)
        code, _, err = self.call(self.show, "--through", "live=19:48:46")
        self.assertEqual(code, 1)
        self.assertIn("00:01", err)

    def test_repeated_actual_durations(self):
        code, out, err = self.call(self.show, "--actual", "bell=60", "--actual", "route=05:20",
                                   "--format", "json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["rows"][2]["start"], "19:36:45")

    def test_input_cannot_be_output_even_with_force(self):
        original = self.show.read_bytes()
        code, _, err = self.call(self.show, "--force", "-o", self.show)
        self.assertEqual(code, 2)
        self.assertIn("input", err)
        self.assertEqual(self.show.read_bytes(), original)

    def test_hard_link_alias_is_rejected(self):
        linked = self.root / "linked.json"
        os.link(self.show, linked)
        self.assertEqual(self.call(self.show, "--force", "-o", linked)[0], 2)
        self.assertTrue(os.path.samefile(self.show, linked))

    def test_no_clobber_and_force(self):
        target = self.root / "sheet.html"
        target.write_bytes(b"before")
        self.assertEqual(self.call(self.show, "-o", target)[0], 2)
        self.assertEqual(target.read_bytes(), b"before")
        self.assertEqual(self.call(self.show, "-o", target, "--force")[0], 0)
        self.assertIn(b"<!doctype html>", target.read_bytes())

    def test_failed_write_preserves_previous_file_and_cleans_temp(self):
        target = self.root / "sheet.html"
        target.write_bytes(b"before")
        with patch("takeboard.cli.os.replace", side_effect=OSError("simulated write error")):
            code, _, err = self.call(self.show, "-o", target, "--force")
        self.assertEqual(code, 2)
        self.assertIn("simulated write error", err)
        self.assertEqual(target.read_bytes(), b"before")
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_invalid_invocations_do_not_emit_partial_reports(self):
        for args in (("--demo", "--actual", "bell"),
                     ("--demo", "--actual", "a=1", "--actual", "a=2"),
                     ("--demo", "--through", "live=19:30"), ("--demo", "--force"),
                     ("--sample", "--title", "X"), ("--demo", "--end", "19:39"),
                     ("--demo", "-o", self.root / "sheet.xyz"),
                     (self.root / "missing.json",), (self.root / "book.txt",)):
            with self.subTest(args=args):
                code, out, err = self.call(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("takeboard:", err)

    def test_argparse_mutually_exclusive_flags(self):
        with self.assertRaises(SystemExit) as raised:
            self.call(self.show, "--through", "live=19:48", "--actual", "map=3")
        self.assertEqual(raised.exception.code, 2)

    def test_module_entry_produces_utf8_with_exact_csv_line_endings(self):
        outcome = subprocess.run([sys.executable, "-m", "takeboard", "--demo", "-f", "csv"],
                                 capture_output=True, check=False)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("夜航电台", outcome.stdout.decode("utf-8"))
        self.assertEqual(outcome.stdout.count(b"\r\n"), 8)
        self.assertNotIn(b"\r\r\n", outcome.stdout)
