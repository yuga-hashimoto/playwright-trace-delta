import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def step(call_id, title, *, duration=100, error=False, complete=True):
    result = [{"type": "before", "callId": call_id, "class": "Test", "method": "test.step",
               "title": title, "startTime": 1000, "params": {"secret": "secret-input"}}]
    if complete:
        end = {"type": "after", "callId": call_id, "endTime": 1000 + duration}
        if error:
            end["error"] = {"message": "secret-message"}
        result.append(end)
    return result


class CommandTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def trace(self, name, events, member="test.trace"):
        target = self.temp / name
        with ZipFile(target, "w") as archive:
            archive.writestr(member, "\n".join(map(json.dumps, events)))
            archive.writestr("resources/ignored", b"secret-resource")
        return target

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "trace_delta.py"), *map(str, args)],
                              text=True, capture_output=True)

    def test_retry_reports_first_outcome_change_then_added_step(self):
        first = self.trace("first.zip", step("a", "open") + step("b", "await ready", error=True))
        retry = self.trace("retry.zip", step("new-a", "open") + step("new-b", "await ready")
                           + step("new-c", "click buy"))
        proc = self.run_cli(first, retry, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = json.loads(proc.stdout)["changes"]
        self.assertEqual([x["kind"] for x in rows], ["outcome", "added"])
        self.assertEqual(rows[0]["before"]["outcome"], "failed")
        self.assertEqual(rows[0]["after"]["outcome"], "passed")
        self.assertNotIn("secret-", proc.stdout)

    def test_insert_does_not_shift_following_steps(self):
        first = self.trace("a.zip", step("a", "open") + step("b", "save"))
        retry = self.trace("b.zip", step("x", "open") + step("z", "wait") + step("y", "save"))
        proc = self.run_cli(first, retry, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = json.loads(proc.stdout)["changes"]
        self.assertEqual([(x["kind"], x["after"]["title"]) for x in rows], [("added", "wait")])

    def test_reports_timing_and_keeps_incomplete_distinct(self):
        first = self.trace("a.zip", step("a", "open", duration=100) + step("b", "click"))
        retry = self.trace("b.zip", step("x", "open", duration=1100) + step("y", "click", complete=False))
        proc = self.run_cli(first, retry, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        changes = json.loads(proc.stdout)["changes"]
        self.assertEqual([x["kind"] for x in changes], ["duration", "outcome"])
        self.assertEqual(changes[1]["after"]["outcome"], "incomplete")

    def test_params_errors_and_raw_terminal_controls_are_not_printed(self):
        first = self.trace("a.zip", step("a", "plain"))
        retry = self.trace("b.zip", step("b", "unsafe\x1b[31m\nline", error=True))
        proc = self.run_cli(first, retry)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("\x1b", proc.stdout)
        self.assertNotIn("secret-", proc.stdout)

    def test_bad_missing_duplicate_and_empty_trace_has_usage_error(self):
        good = self.trace("good.zip", step("a", "open"))
        missing = self.trace("missing.zip", [], member="0-trace.trace")
        invalid = self.temp / "invalid.zip"
        invalid.write_text("not a zip")
        empty = self.trace("empty.zip", [])
        duplicate = self.trace("dup.zip", step("x", "first") + step("x", "second"))
        for source in [missing, invalid, empty, duplicate]:
            with self.subTest(source=source):
                proc = self.run_cli(source, good)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("trace-delta:", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_no_change_and_invalid_threshold(self):
        trace = self.trace("same.zip", step("a", "open"))
        same = self.run_cli(trace, trace, "--json")
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual(json.loads(same.stdout)["changes"], [])
        self.assertEqual(self.run_cli(trace, trace, "--min-ms", "nan").returncode, 2)


if __name__ == "__main__":
    unittest.main()
