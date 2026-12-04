import importlib.machinery
import json
import os
import sys
from contextlib import contextmanager
from functools import wraps
from threading import get_native_id, local
from time import monotonic_ns


def now():
    return monotonic_ns() // 1000


def log(kind, *values):
    os.write(telemetry, (json.dumps((kind, *values)) + '\n').encode())


def instrument(app):
    from sudoku import storage
    from sudoku.game import Game
    from sudoku.refill import Refill
    from sudoku.storage import QUEUE_LIMIT, Save, Session, _transaction, state_path

    mode = os.environ['SUDOKU_LATENCY_MODE']
    path = state_path()
    if path.exists():
        raise RuntimeError('The latency probe requires a new state database')
    session = Session(path, app.load_pack())
    game = session.start(app.Difficulty('Hard'))
    if game.puzzle.givens != '000000090002500080960002000000810600000005000308024050543000000010000008070060000':
        raise RuntimeError('The scripted move sequence requires the original Hard seed')
    game.select(1)
    session.save(Save.capture(game))
    if mode == 'refill':
        with _transaction(path) as db:
            db.execute('UPDATE puzzles SET consumed = 1')

    context = local()
    waiting = []
    pending = []
    ready = False

    @contextmanager
    def timed_transaction(path):
        enqueuing = getattr(context, 'enqueuing', False)
        with _transaction(path) as db:
            if enqueuing:
                start = now()
                log('enqueue_start', start)
            yield db
        if enqueuing:
            context.enqueue_transaction = start, now()

    def span(owner, name, *, storage=False, label=None):
        original = getattr(owner, name)

        @wraps(original)
        def measure(*args, **kwargs):
            row = getattr(context, 'row', None)
            start = now()
            enqueue = storage and name == 'enqueue'
            if enqueue:
                context.enqueuing = True
            success = False
            try:
                result = original(*args, **kwargs)
                success = True
                return result
            finally:
                end = now()
                if row is not None:
                    row[label or name] = end - start
                if storage:
                    log(name, start, end, success, result if success else None, get_native_id())
                if enqueue:
                    context.enqueuing = False
                    if success and result:
                        log('accepted_enqueue', *context.enqueue_transaction)

        setattr(owner, name, measure)

    storage._transaction = timed_transaction
    span(Session, 'save', storage=True)
    span(Session, 'enqueue', storage=True)
    span(app._SudokuWindow, '_save_game', label='handoff')
    span(Game, 'snapshot')
    maintain = Refill.maintain
    finish = Refill._finish

    def refill_maintain(self):
        previous = self._worker
        start = now()
        maintain(self)
        if self._worker is not None and self._worker is not previous:
            log('refill', start, True)

    def refill_finish(self, tier, error):
        start = now()
        log('refill', start, False)
        try:
            return finish(self, tier, error)
        finally:
            log('refill_finish', start, now())

    Refill.maintain = refill_maintain
    Refill._finish = refill_finish

    def action(name, identify):
        original = getattr(app._PlayView, name)

        @wraps(original)
        def measure(view, *args):
            if not ready:
                return original(view, *args)
            start = now()
            row = {'input': identify(*args), 'start': start}
            context.row = row
            try:
                result = original(view, *args)
            finally:
                row['end'] = now()
                context.row = None
            g = view._game
            row.update(selected=g.selected, digit=g.digit(1), notes=g.candidate_mask(1), candidate=g.candidate_mode)
            waiting.append(row)
            log('event', row)
            return result

        setattr(app._PlayView, name, measure)

    action('_on_key', lambda controller, key, *_: app.Gdk.keyval_name(key))
    action('_pick_cell', lambda button, cell: f'click:{cell}')

    def painted(clock):
        end = now()
        for row in waiting:
            row.update(paint=end, frame=clock.get_frame_counter())
            pending.append((row, clock.get_current_timings()))
        waiting.clear()

    def collect():
        for row, timings in pending[:]:
            if timings.get_complete():
                row['present'] = timings.get_presentation_time()
                log('frame', row)
                pending.remove((row, timings))
        return True

    init_window = app._SudokuWindow.__init__

    def start(window):
        window._show_game(window._session.active)
        clock = window.get_frame_clock()
        clock.connect_after('after-paint', painted)
        app.GLib.timeout_add(7, collect)
        return False

    def announce(window):
        nonlocal ready
        if mode == 'idle' and any(window._session.queued(tier) != QUEUE_LIMIT for tier in app.Difficulty):
            return True
        view = window._viewport.get_child()
        if not isinstance(view, app._PlayView):
            return True
        ok, bounds = view._cells[0].compute_bounds(window)
        if not ok or bounds.get_width() < 1:
            return True
        ready = True
        log('ready', window.get_width(), window.get_height(), bounds.get_x(), bounds.get_y(),
            bounds.get_width(), bounds.get_height(), view._game.puzzle.givens, view._game.candidate_mask(1),
            window._refill._worker is not None, app.Gdk.Display.get_default().get_name(),
            window.get_renderer().__gtype__.name)
        return False

    def init(window, *args, **kwargs):
        init_window(window, *args, **kwargs)
        app.GLib.timeout_add(50, start, window)
        app.GLib.timeout_add(350, announce, window)

    app._SudokuWindow.__init__ = init


class Loader(importlib.machinery.SourceFileLoader):
    def exec_module(self, module):
        super().exec_module(module)
        instrument(module)


class Finder:
    def find_spec(self, fullname, path, target=None):
        if fullname == 'sudoku.app':
            spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
            spec.loader = Loader(fullname, spec.origin)
            return spec


if filename := os.environ.get('SUDOKU_LATENCY_PROBE'):
    telemetry = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    sys.meta_path.insert(0, Finder())
