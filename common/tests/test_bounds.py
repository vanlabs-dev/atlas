"""Reads with a size limit (change: bounded-reads; audit 2026-12-07,
item P4, task M2-6)."""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import atlas_bounds  # noqa: E402


class CountingBody(io.BytesIO):
    """A response body that records how much was asked of it."""

    def __init__(self, data):
        super().__init__(data)
        self.asked = []

    def read(self, size=-1):
        self.asked.append(size)
        return super().read(size)


def py(code):
    return [sys.executable, "-c", code]


class ReadBodyTests(unittest.TestCase):
    def test_a_body_at_the_limit_is_returned_whole(self):
        self.assertEqual(atlas_bounds.read_body(io.BytesIO(b"x" * 10), 10),
                         b"x" * 10)

    def test_a_body_over_the_limit_is_refused(self):
        with self.assertRaises(atlas_bounds.TooLarge) as caught:
            atlas_bounds.read_body(io.BytesIO(b"x" * 11), 10)
        self.assertEqual(caught.exception.limit, 10)
        self.assertIn("10 bytes", str(caught.exception))

    def test_the_read_asks_for_one_byte_past_the_limit(self):
        body = CountingBody(b"x" * 5000)
        with self.assertRaises(atlas_bounds.TooLarge):
            atlas_bounds.read_body(body, 100)
        self.assertEqual(body.asked, [101])

    def test_too_large_is_a_value_error(self):
        self.assertTrue(issubclass(atlas_bounds.TooLarge, ValueError))


class ReadTextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, data):
        path = os.path.join(self.tmp, "f.txt")
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_a_file_at_the_limit_is_returned_whole(self):
        self.assertEqual(atlas_bounds.read_text(self.write(b"abc\n"), 4),
                         "abc\n")

    def test_a_file_over_the_limit_is_refused(self):
        with self.assertRaises(atlas_bounds.TooLarge):
            atlas_bounds.read_text(self.write(b"abcde"), 4)

    def test_text_matches_a_text_mode_read(self):
        path = self.write(b"a\r\nb\rc\n\xff")
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            expected = handle.read()
        self.assertEqual(atlas_bounds.read_text(path, 100), expected)

    def test_a_missing_file_raises_os_error(self):
        with self.assertRaises(OSError):
            atlas_bounds.read_text(os.path.join(self.tmp, "none"), 4)


class RunCappedTests(unittest.TestCase):
    def test_output_and_exit_code_are_returned(self):
        code, out, err = atlas_bounds.run_capped(
            py("import sys; print('out'); print('err', file=sys.stderr); "
               "sys.exit(3)"), max_bytes=1000)
        self.assertEqual((code, out.strip(), err.strip()),
                         (3, b"out", b"err"))

    def test_output_at_the_limit_is_returned_whole(self):
        code, out, _ = atlas_bounds.run_capped(
            py("import sys; sys.stdout.write('x' * 5000)"), max_bytes=5000)
        self.assertEqual((code, len(out)), (0, 5000))

    def test_stdout_over_the_limit_stops_the_command(self):
        started = time.monotonic()
        with self.assertRaises(atlas_bounds.TooLarge) as caught:
            atlas_bounds.run_capped(
                py("import sys, time\n"
                   "sys.stdout.write('x' * 200000); sys.stdout.flush()\n"
                   "time.sleep(60)"), max_bytes=1000, timeout=30)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(caught.exception.limit, 1000)

    def test_stderr_over_the_limit_stops_the_command(self):
        with self.assertRaises(atlas_bounds.TooLarge):
            atlas_bounds.run_capped(
                py("import sys; sys.stderr.write('x' * 200000)"),
                max_bytes=1000, timeout=30)

    def test_a_timeout_stops_the_command(self):
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            atlas_bounds.run_capped(py("import time; time.sleep(60)"),
                                    max_bytes=1000, timeout=0.5)
        self.assertLess(time.monotonic() - started, 20)

    def test_input_larger_than_a_pipe_reaches_the_command(self):
        data = b"line\n" * 100000
        code, out, _ = atlas_bounds.run_capped(
            py("import sys; d = sys.stdin.buffer.read(); "
               "sys.stdout.write(str(len(d)))"),
            max_bytes=1000, timeout=30, stdin=data)
        self.assertEqual((code, out), (0, str(len(data)).encode()))

    def test_a_command_that_ignores_its_input_still_returns(self):
        code, out, _ = atlas_bounds.run_capped(
            py("print('done')"), max_bytes=1000, timeout=30,
            stdin=b"x" * 500000)
        self.assertEqual((code, out.strip()), (0, b"done"))

    def test_no_input_means_an_empty_stdin(self):
        code, out, _ = atlas_bounds.run_capped(
            py("import sys; sys.stdout.write(repr(sys.stdin.read()))"),
            max_bytes=1000, timeout=30)
        self.assertEqual((code, out), (0, b"''"))

    def test_a_missing_command_raises(self):
        with self.assertRaises(FileNotFoundError):
            atlas_bounds.run_capped(["atlas-no-such-command"], max_bytes=10)


if __name__ == "__main__":
    unittest.main()
