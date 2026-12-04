import os
import signal
import sys
import unittest
from contextlib import suppress
from pathlib import Path
from queue import Queue
from select import POLLIN, poll
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from sudoku.engine import Difficulty, Engine
from sudoku.pack import load_pack
from sudoku.refill import Refill
from sudoku.storage import Session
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
        session.save()
        refill = self.refill(session, self.executable(f"print({_transcript(GIVENS)!r})"))
        refill.request(hard)
        completed = self.results.get(timeout=3)
        self.assertFalse(session.available(hard))
        self.assertTrue(session.available(extreme))
        refill.cancel_request()
        completed()

        self.assertIs(session.active, current)
        self.assertTrue(session.available(hard))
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

    def test_close_kills_and_reaps_running_worker(self):
        session = Session(self.path, ())
        pid_file = self.root / "pid"
        engine = self.executable(
            f"import os, subprocess, sys, time\nfrom pathlib import Path\n"
            f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'])\n"
            f"Path({str(pid_file)!r}).write_text(f'{{os.getpid()}} {{child.pid}}')\ntime.sleep(20)"
        )
        refill = self.refill(session, engine)
        refill.maintain()
        deadline = monotonic() + 3
        while not pid_file.exists() or not pid_file.stat().st_size:
            self.assertLess(monotonic(), deadline, "worker did not start")
            sleep(0.01)
        pid, child_pid = map(int, pid_file.read_text().split())
        child_handle = os.pidfd_open(child_pid)
        self.addCleanup(os.close, child_handle)

        def kill_child():
            with suppress(ProcessLookupError):
                signal.pidfd_send_signal(child_handle, signal.SIGKILL)

        self.addCleanup(kill_child)
        started = monotonic()
        refill.close()
        self.assertLess(monotonic() - started, 3, "shutdown waited for the worker timeout")
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        exited = poll()
        exited.register(child_handle, POLLIN)
        self.assertTrue(exited.poll(1000), "worker descendant is still running")
        self.assertTrue(self.results.empty())
        self.assertFalse(session.available(Difficulty.HARD))
