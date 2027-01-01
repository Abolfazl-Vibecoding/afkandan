import os
import sys
import time
import unittest

from afkandan.core.errors import CommandExecutionError
from afkandan.core.runner import SubprocessRunner


class SubprocessRunnerTests(unittest.TestCase):
    def setUp(self):
        self.runner = SubprocessRunner()

    def py(self, code: str, *args: str) -> list[str]:
        return [sys.executable, "-c", code, *args]

    def test_captured_success_and_combined_output(self):
        argv = self.py("import sys; print('out'); print('err', file=sys.stderr)")
        result = self.runner.run(argv, timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "out\n")
        self.assertEqual(result.stderr, "err\n")
        self.assertEqual(result.combined, "out\nerr")
        self.assertEqual(result.argv, tuple(argv))

    def test_nonzero_exit_is_returned_not_raised(self):
        result = self.runner.run(self.py("import sys; sys.exit(3)"), timeout=20)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_arguments_are_passed_literally_without_a_shell(self):
        payload = "bash; rm -rf / && $(id) `id` | cat"
        result = self.runner.run(self.py("import sys; print(sys.argv[1])", payload), timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.rstrip("\n"), payload)

    def test_stdin_is_devnull_so_tools_see_immediate_eof(self):
        result = self.runner.run(self.py("import sys; print(repr(sys.stdin.read()))"), timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "''")

    def test_explicit_environment_is_used(self):
        base_env = {"PATH": os.environ.get("PATH", ""), "AFKANDAN_TEST": "yes"}
        result = self.runner.run(
            self.py(
                "import os; print(os.environ.get('AFKANDAN_TEST', 'missing')); "
                "print(os.environ.get('SECRET_TOKEN', 'missing'))"
            ),
            env=base_env,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), ["yes", "missing"])

    def test_streaming_delivers_lines_and_returns_full_output(self):
        code = (
            "import sys\n"
            "for line in ('one', 'two', 'three'):\n"
            "    print(line, flush=True)\n"
            "print('err-line', file=sys.stderr, flush=True)\n"
        )
        received: list[str] = []
        result = self.runner.run(self.py(code), timeout=20, on_output=received.append)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(received, ["one\n", "two\n", "three\n", "err-line\n"])
        self.assertEqual(result.stdout, "one\ntwo\nthree\nerr-line\n")
        self.assertEqual(result.stderr, "")

    def test_streaming_callback_exception_does_not_abort_command(self):
        code = "for line in ('a', 'b'): print(line, flush=True)"
        received: list[str] = []

        def callback(line: str) -> None:
            received.append(line)
            raise RuntimeError("render failure")

        result = self.runner.run(self.py(code), timeout=20, on_output=callback)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(received, ["a\n", "b\n"])

    def test_invalid_utf8_output_is_replaced_not_fatal(self):
        code = "import sys; sys.stdout.buffer.write(b'bad\\xff\\n'); sys.stdout.flush()"
        result = self.runner.run(self.py(code), timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertIn("bad", result.stdout)
        self.assertIn("\ufffd", result.stdout)

    def test_missing_binary_raises_command_execution_error(self):
        with self.assertRaises(CommandExecutionError) as ctx:
            self.runner.run(["/nonexistent/afkandan-missing-binary"], timeout=5)
        self.assertTrue(str(ctx.exception))

    def test_empty_argv_raises_value_error(self):
        with self.assertRaises(ValueError):
            self.runner.run([], timeout=5)

    def test_captured_timeout_raises_quickly(self):
        started = time.monotonic()
        with self.assertRaises(CommandExecutionError) as ctx:
            self.runner.run(
                self.py("import time; print('partial', flush=True); time.sleep(20)"),
                timeout=0.4,
            )
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 8.0)
        self.assertTrue(str(ctx.exception))

    def test_streaming_timeout_keeps_partial_output(self):
        code = "import time; print('started', flush=True); time.sleep(20)"
        received: list[str] = []
        started = time.monotonic()
        with self.assertRaises(CommandExecutionError) as ctx:
            self.runner.run(self.py(code), timeout=0.6, on_output=received.append)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 8.0)
        self.assertEqual(received, ["started\n"])
        self.assertIn("started", ctx.exception.output)


if __name__ == "__main__":
    unittest.main()
