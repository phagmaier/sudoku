import os
import signal
import subprocess
import sys
import unittest
from contextlib import suppress
from pathlib import Path
from queue import Queue
from select import POLLIN, poll
from tempfile import TemporaryDirectory
from textwrap import dedent
from time import monotonic, sleep
from unittest.mock import patch

from sudoku.engine import Difficulty, Engine
from sudoku.pack import load_pack
from sudoku.refill import Refill
from sudoku.storage import Save, Session
from tests.test_engine import GIVENS, SOLUTION, _transcript


class RefillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzles = load_pack()

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "state.sqlite3"
        self.results = Queue()
        self.retries = set()
        self.worker = self.root / "worker"

    def refill(self, session, engine):
        def schedule_retry(callback):
            self.retries.add(callback)
            return lambda: self.retries.remove(callback)

        refill = Refill(session, engine, self.results.put, lambda: None, schedule_retry)
        self.addCleanup(refill.close)
        return refill

    def complete(self):
        self.results.get(timeout=3)()

    def executable(self, body):
        self.worker.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        self.worker.chmod(0o700)
        return Engine(str(self.worker))

    def test_late_result_after_cancel_preserves_active_game_and_new_puzzle(self):
        hard, extreme = Difficulty.HARD, Difficulty.EXTREME
        session = Session(self.path, (self.puzzles[0], self.puzzles[3]))
        current = session.start(hard)
        current.enter(7)
        session.save(Save.capture(current))
        refill = self.refill(session, self.executable(f"print({_transcript(GIVENS)!r})"))
        self.assertFalse(session.available(hard))
        self.assertTrue(session.available(extreme))
        refill.request(hard)
        refill.cancel_request()
        self.complete()

        self.assertIs(session.active, current)
        self.assertTrue(session.available(hard))
        refill.close()
        reopened = Session(self.path, ())
        self.assertEqual(reopened.active.digit(0), 7)
        self.assertEqual(reopened.start(hard, replace=True).puzzle.givens, GIVENS)

    def test_requested_empty_tier_goes_next_without_starving_other_tiers(self):
        hard, extreme, impossible = Difficulty
        session = Session(self.path, ())
        jobs, releases = Queue(), Queue()
        puzzles = {tier: next(p for p in self.puzzles if p.difficulty == tier) for tier in Difficulty}

        def generate_for_test(tier, **kwargs):
            jobs.put(tier)
            return releases.get(timeout=3)

        class ControlledEngine:
            generate = staticmethod(generate_for_test)

        refill = self.refill(session, ControlledEngine())
        self.addCleanup(releases.put, ())
        refill.maintain()
        self.assertEqual(jobs.get(timeout=3), hard)
        refill.request(impossible)
        releases.put((puzzles[hard],))
        self.complete()
        self.assertEqual(jobs.get(timeout=3), impossible)
        releases.put(())
        self.complete()
        refill.request(impossible)
        self.assertEqual(jobs.get(timeout=3), extreme)
        releases.put((puzzles[extreme],))
        self.complete()
        self.assertEqual(jobs.get(timeout=3), impossible)
        releases.put((puzzles[impossible],))
        self.complete()
        self.assertTrue(all(session.available(tier) for tier in Difficulty))

    def test_partial_failure_allows_other_refills_and_close_cancels_retry(self):
        hard, extreme = Difficulty.HARD, Difficulty.EXTREME
        hard_puzzle = next(p for p in self.puzzles if p.difficulty == hard)
        extreme_puzzle = next(p for p in self.puzzles if p.difficulty == extreme)
        session = Session(self.path, (p for p in self.puzzles if p not in (hard_puzzle, extreme_puzzle)))

        class ControlledEngine:
            def generate(self, tier, **kwargs):
                return (extreme_puzzle,) if tier == extreme else ()

        refill = self.refill(session, ControlledEngine())
        refill.maintain()
        self.complete()
        self.assertEqual(session.queued(hard), 2)
        self.assertTrue(self.retries)
        self.complete()
        self.assertEqual(session.queued(extreme), 3)
        self.assertTrue(self.retries)

        refill.close()
        self.assertFalse(self.retries)

    def test_manual_retry_cancels_pending_retry_after_last_ready_puzzle_is_played(self):
        hard = Difficulty.HARD
        ready = next(p for p in self.puzzles if p.difficulty == hard)
        session = Session(self.path, (p for p in self.puzzles if p.difficulty != hard or p == ready))
        refill = self.refill(session, self.executable("raise SystemExit(7)"))
        refill.maintain()
        self.complete()
        self.assertTrue(self.retries)

        game = session.start(hard)
        self.assertFalse(session.available(hard))
        self.assertIsNotNone(refill.failure(hard))
        self.executable(f"print({_transcript(GIVENS)!r})")
        refill.request(hard)
        self.assertFalse(self.retries)
        self.complete()

        self.assertTrue(session.available(hard))
        self.assertIs(session.active, game)

    def test_timeout_makes_only_that_tier_retryable(self):
        hard, extreme, impossible = Difficulty
        session = Session(self.path, (p for p in self.puzzles if p.difficulty != hard))
        engine = self.executable("import time\ntime.sleep(20)")

        class QuickEngine:
            def generate(self, tier, **kwargs):
                return engine.generate(tier, **(kwargs | {"timeout": 0.3}))

        refill = self.refill(session, QuickEngine())
        refill.maintain()
        self.complete()
        self.assertIn("timed out", refill.failure(hard))
        self.assertFalse(self.retries)
        self.assertIsNone(session.start(hard))
        self.assertTrue(session.available(extreme))
        self.assertTrue(session.available(impossible))
        self.executable(f"print({_transcript(GIVENS)!r})")
        refill.request(hard)
        self.complete()
        self.assertIsNone(refill.failure(hard))
        self.assertEqual(session.start(hard).puzzle.solution, SOLUTION)

    def worker_with_child(self, *, on_release=None):
        pid_file = self.root / "pids"
        release = self.root / "release"
        child_redirects = (", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL"
                           if on_release is not None else "")
        engine = self.executable(
            f"import os, subprocess, sys, time\nfrom pathlib import Path\n"
            f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)']{child_redirects})\n"
            f"pids = Path({str(pid_file)!r})\n"
            f"staging = pids.with_suffix('.tmp')\n"
            f"staging.write_text(f'{{os.getpid()}} {{child.pid}}')\nstaging.rename(pids)\n"
            f"while not Path({str(release)!r}).exists():\n    time.sleep(0.01)\n"
            f"{on_release or ''}"
        )
        return engine, pid_file, release

    def start_worker_with_child(self, session, *, on_release=None):
        engine, pid_file, release = self.worker_with_child(on_release=on_release)
        refill = self.refill(session, engine)
        refill.maintain()
        deadline = monotonic() + 3
        while not pid_file.exists():
            self.assertLess(monotonic(), deadline, "worker did not start")
            sleep(0.01)
        pid, child_pid = map(int, pid_file.read_text().split())
        child_handle = os.pidfd_open(child_pid)
        self.addCleanup(os.close, child_handle)

        def kill_child():
            with suppress(ProcessLookupError):
                signal.pidfd_send_signal(child_handle, signal.SIGKILL)

        self.addCleanup(kill_child)
        exited = poll()
        exited.register(child_handle, POLLIN)
        return refill, pid, exited, release

    def test_timeout_allows_another_tier_to_refill_before_signaled_workers_exit(self):
        hard, extreme = Difficulty.HARD, Difficulty.EXTREME
        missing = next(p for p in self.puzzles if p.difficulty == extreme)
        session = Session(self.path, (p for p in self.puzzles if p.difficulty != hard and p != missing))
        generate = Engine.generate

        def generate_with_short_timeout(engine, tier, **kwargs):
            if tier == hard:
                kwargs["timeout"] = 1
            return generate(engine, tier, **kwargs)

        killpg = os.killpg
        with (
            patch.object(Engine, "generate", generate_with_short_timeout),
            patch.object(os, "killpg") as signal_group,
            patch.object(signal, "pidfd_send_signal"),
        ):
            refill, pid, child_exited, _ = self.start_worker_with_child(session)
            try:
                transcript = _transcript(GIVENS).replace("\tHARD\t", "\tUNFAIR\t")
                self.executable(f"print({transcript!r})")
                self.complete()
                self.assertIn("timed out", refill.failure(hard))
                signal_group.assert_any_call(pid, signal.SIGKILL)
                self.complete()
                self.assertEqual(session.queued(extreme), 3)
                self.assertFalse(child_exited.poll(0))
                refill.close()
            finally:
                with suppress(ProcessLookupError):
                    killpg(pid, signal.SIGKILL)

        deadline = monotonic() + 2
        while True:
            try:
                os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
            except ChildProcessError:
                break
            self.assertLess(monotonic(), deadline, "launcher was not reaped after it exited")
            sleep(0.01)

    def test_close_preserves_saved_game_before_signaled_workers_exit(self):
        saved = self.puzzles[0]
        session = Session(self.path, (saved,))
        game = session.start(saved.difficulty)
        game.enter(7)
        session.save(Save.capture(game))

        engine, pid_file, _ = self.worker_with_child()
        quit_app = dedent("""
            import os
            import signal
            import sys
            from pathlib import Path
            from queue import Queue
            from time import sleep
            from unittest.mock import patch

            from sudoku.engine import Engine
            from sudoku.refill import Refill
            from sudoku.storage import Session

            state, executable, pid_file = sys.argv[1:]
            ready = Path(pid_file)
            results = Queue()
            refill = Refill(Session(Path(state), ()), Engine(executable),
                            results.put, lambda: None, lambda _: None)
            with patch.object(os, "killpg"), patch.object(signal, "pidfd_send_signal"):
                refill.maintain()
                while not ready.exists():
                    sleep(0.01)
                refill.close()
                assert results.empty()
        """)
        try:
            subprocess.run([sys.executable, "-c", quit_app, str(self.path), engine.executable,
                            str(pid_file)], check=True, timeout=3)
            launcher, child = map(int, pid_file.read_text().split())
            os.kill(launcher, 0)
            os.kill(child, 0)
            reopened = Session(self.path, ())
            self.assertEqual(reopened.active.puzzle, saved)
            self.assertEqual(reopened.active.digit(0), 7)
        finally:
            if pid_file.exists():
                launcher, _ = map(int, pid_file.read_text().split())
                with suppress(ProcessLookupError):
                    os.killpg(launcher, signal.SIGKILL)

    def test_worker_success_cleans_up_redirected_descendant(self):
        hard = Difficulty.HARD
        session = Session(self.path, self.puzzles[1:])
        refill, _, exited, release = self.start_worker_with_child(
            session, on_release=f"print({_transcript(GIVENS)!r})"
        )
        release.touch()
        self.complete()
        self.assertIsNone(refill.failure(hard))
        self.assertEqual(session.queued(hard), 3)
        self.assertTrue(exited.poll(0), "worker descendant is still running")

    def test_worker_failure_cleans_up_redirected_descendant(self):
        previous = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGCHLD, previous)
        hard = Difficulty.HARD
        session = Session(self.path, self.puzzles[1:])
        refill, _, exited, release = self.start_worker_with_child(
            session, on_release="print('launch failed', file=sys.stderr)\nsys.exit(7)"
        )
        release.touch()
        self.complete()
        self.assertIn("exited with status 7: launch failed", refill.failure(hard))
        self.assertTrue(exited.poll(0), "worker descendant is still running")

    def test_worker_group_is_signaled_before_its_id_can_be_reused(self):
        engine = self.executable(f"print({_transcript(GIVENS)!r})")
        killpg = os.killpg
        signaled = []

        def signal_owned_group(pgid, sig):
            status = os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
            self.assertIsNotNone(status)
            signaled.append(status.si_pid)
            killpg(pgid, sig)

        with patch.object(os, "killpg", side_effect=signal_owned_group):
            engine.generate(Difficulty.HARD, count=1, attempts=1, timeout=2)
        (pid,) = signaled
        with self.assertRaises(ChildProcessError):
            os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG)

    def test_close_cleans_up_redirected_descendant_after_launcher_exit(self):
        session = Session(self.path, self.puzzles[1:])
        refill, pid, exited, release = self.start_worker_with_child(
            session, on_release="sys.exit(7)"
        )
        launcher_handle = os.pidfd_open(pid)
        self.addCleanup(os.close, launcher_handle)
        launcher_exited = poll()
        launcher_exited.register(launcher_handle, POLLIN)
        release.touch()
        self.assertTrue(launcher_exited.poll(3000), "worker launcher did not exit")
        refill.close()
        self.assertTrue(exited.poll(0), "worker descendant is still running")

    def test_close_kills_and_reaps_running_worker(self):
        session = Session(self.path, ())
        refill, pid, exited, _ = self.start_worker_with_child(session)
        started = monotonic()
        refill.close()
        self.assertLess(monotonic() - started, 3, "shutdown waited for the worker timeout")
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertTrue(exited.poll(0), "worker descendant is still running")
        self.assertTrue(self.results.empty())
        self.assertFalse(session.available(Difficulty.HARD))
