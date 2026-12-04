from argparse import ArgumentParser
from collections import defaultdict
from math import ceil
from pathlib import Path
from random import Random
from statistics import median
from subprocess import PIPE, STDOUT, Popen, SubprocessError, check_output, run
from tempfile import mkdtemp
from time import monotonic_ns, sleep, time_ns
import json
import os
import re


APP_ID = 'io.github.phagmaier.Sudoku'
DAY_US = 86_400_000_000
WIRE = re.compile(
    r'^\[(\d+):(\d+):(\d+)\.(\d+)\].*?-> '
    r'(?:zwp_virtual_keyboard_v1#\d+\.key\(\d+, \d+, 1\)|zwlr_virtual_pointer_v1#\d+\.button\(\d+, \d+, 0\))',
    re.M,
)
PRESENTED = re.compile(r'wp_presentation_feedback#\d+\.presented\((\d+), (\d+), (\d+), (\d+), \d+, \d+, (\d+)\)')
CLICK = ('wlrctl', 'pointer', 'click', 'left')
UNDO = ('wtype', '-M', 'ctrl', '-k', 'z', '-m', 'ctrl')


def key(value):
    return ('wtype', '-k', value)


SEQUENCE = (
    ('click', CLICK, ('click:0', 0, 0, 148, False)),
    ('arrow', key('Right'), ('Right', 1, 0, 148, False)),
    ('digit', key('8'), ('8', 1, 8, 0, False)),
    ('clear', key('Delete'), ('Delete', 1, 0, 148, False)),
    ('undo-entry', UNDO, ('z', 1, 8, 0, False)),
    ('prep-empty', UNDO, ('z', 1, 0, 148, False)),
    ('prep-candidate', key('Tab'), ('Tab', 1, 0, 148, True)),
    ('candidate', key('8'), ('8', 1, 0, 20, True)),
    ('undo-candidate', UNDO, ('z', 1, 0, 148, True)),
    ('prep-normal', key('Tab'), ('Tab', 1, 0, 148, False)),
)
EXPECTED = {label: expected for label, _, expected in SEQUENCE}


def hypr(*args):
    return check_output(['hyprctl', *args], text=True, timeout=3)


def inspect(subject):
    return json.loads(hypr(subject, '-j'))


def dispatch(expression):
    if (result := hypr('dispatch', expression).strip()) != 'ok':
        raise RuntimeError(result)


def await_record(log, process, kind, timeout):
    deadline = monotonic_ns() + timeout * 10**9
    while monotonic_ns() < deadline and process.poll() is None:
        line = log.readline()
        if line:
            tag, *values = json.loads(line)
            if tag == kind:
                return values
        else:
            sleep(0.005)
    raise RuntimeError(f'No {kind} in {log.name}')


def clock_offset():
    before = monotonic_ns()
    wall = time_ns()
    after = monotonic_ns()
    if after - before > 100_000:
        raise RuntimeError('Uncertain real-to-monotonic clock offset')
    return (wall - (before + after) // 2) // 1000


def send(command, env):
    start = monotonic_ns() // 1000
    offset = clock_offset()
    result = run(command, stdout=PIPE, stderr=STDOUT, env=env, text=True, check=True, timeout=2)
    if abs(clock_offset() - offset) > 100:
        raise RuntimeError('Clock offset changed during input injection')
    if not (request := WIRE.search(result.stdout)):
        raise RuntimeError(f'No virtual input timestamp: {result.stdout}')
    h, m, s, us = map(int, request.groups())
    stamp = ((h * 60 + m) * 60 + s) * 10**6 + us
    sent = start + (stamp - offset - start + DAY_US // 2) % DAY_US - DAY_US // 2
    if not start <= sent <= monotonic_ns() // 1000:
        raise RuntimeError('Wayland request timestamp is outside the helper invocation')
    return sent


def state(row):
    return tuple(row[name] for name in ('input', 'selected', 'digit', 'notes', 'candidate'))


def stop(process, scope, workspace):
    try:
        for window in inspect('clients'):
            if window['workspace']['name'] == workspace and window['class'] == APP_ID:
                selector = json.dumps(f'address:{window["address"]}')
                dispatch(f'hl.dsp.window.close({{window={selector}}})')
        status = process.wait(timeout=8)
    except (SubprocessError, RuntimeError, OSError, ValueError):
        try:
            run(['systemctl', '--user', 'stop', scope], check=True, timeout=8)
        finally:
            process.wait(timeout=5)
        raise
    if status:
        raise RuntimeError(f'Disposable launch exited with status {status}')


def sequence(mode):
    return SEQUENCE[:1] if mode == 'enqueue' else SEQUENCE


def record(args):
    work = Path(mkdtemp(prefix=f'sudoku-{args.mode}-', dir='/dev/shm'))
    savedir = mkdtemp(prefix='sudoku-latency-', dir=args.state_root.resolve())
    scope = f'{work.name}.scope'
    print(f'Trace: {work}\nDisposable XDG_STATE_HOME: {savedir}', flush=True)
    workspace = f'name:{work.name}'
    original = inspect('activeworkspace')
    restore = str(original['id']) if original['id'] > 0 else f"name:{original['name']}"
    trace = (['strace', '-f', '-tttTy', '-e', 'trace=fdatasync,fsync', '-o', str(work / 'sync')]
             if args.strace else [])
    wire_env = dict(os.environ, WAYLAND_DEBUG='client', NO_COLOR='1')
    app_env = dict(wire_env, XDG_STATE_HOME=savedir, GDK_BACKEND='wayland',
                   PYTHONPATH=str(Path(__file__).resolve().parent),
                   SUDOKU_LATENCY_MODE='idle' if args.mode == 'idle' else 'refill',
                   SUDOKU_LATENCY_PROBE=str(work / 'probe'))
    rng = Random(41015)
    (work / 'probe').touch()
    dispatch(f'hl.dsp.focus({{workspace={json.dumps(workspace)}}})')
    try:
        with (work / 'app').open('w') as protocol, (work / 'input').open('w') as inputs, (work / 'probe').open() as log:
            process = Popen(['systemd-run', '--user', '--scope', '--quiet', f'--unit={scope}',
                             'dbus-run-session', '--', *trace, str(args.package.resolve() / 'bin/sudoku')],
                            env=app_env, stdout=protocol, stderr=STDOUT)
            try:
                w, h, x, y, cw, ch, _, _, refill, backend, renderer = await_record(log, process, 'ready', 20)
                client = inspect('activewindow')
                if client.get('class') != APP_ID or client['workspace']['name'] != work.name:
                    raise RuntimeError('Sudoku is not focused in the disposable workspace')
                print(f'{w}x{h}, {backend}, {renderer}, refill at startup: {refill}', flush=True)
                ax, ay = client['at']
                dispatch(f'hl.dsp.cursor.move({{x={int(ax + x + cw / 2)}, y={int(ay + y + ch / 2)}}})')
                sleep(0.04)
                for _ in range(args.cycles):
                    for label, command, expected in sequence(args.mode):
                        if args.mode == 'enqueue':
                            armed = monotonic_ns() // 1000
                            while (await_record(log, process, 'enqueue_start', 15)[0]) < armed:
                                pass
                        if inspect('activewindow').get('address') != client['address']:
                            raise RuntimeError('Sudoku lost focus during the trace')
                        sent = send(command, wire_env)
                        print(json.dumps((label, sent)), file=inputs, flush=True)
                        row, = await_record(log, process, 'frame', 3)
                        if state(row) != expected or row['start'] < sent or not row['present']:
                            raise RuntimeError(f'Unexpected state or frame for {label}: {row}')
                        sleep(rng.uniform(0.003, 0.017))
            finally:
                stop(process, scope, work.name)
    finally:
        try:
            if inspect('activeworkspace')['name'] == work.name:
                dispatch(f'hl.dsp.focus({{workspace={json.dumps(restore)}}})')
        except (SubprocessError, RuntimeError, OSError, ValueError) as exc:
            print(f'Could not restore the workspace: {exc}', flush=True)
    (work / 'complete').write_text(json.dumps((args.mode, args.cycles)))
    return work


def json_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def activity(mode, transitions, finishes, sent, present):
    if mode != 'refill':
        return mode
    active = next((running for stamp, running in reversed(transitions) if stamp <= sent), False)
    overlaps_finish = any(begin < present and sent < end for begin, end in finishes)
    return 'refill' if active or overlaps_finish else 'drained'


def stats(values):
    ordered = sorted(value for value in values if value is not None)
    if not ordered:
        return 'n/a'
    return f'{median(ordered)/1000:.2f}/{ordered[ceil(0.95*len(ordered))-1]/1000:.2f}'


def report(paths):
    groups = defaultdict(list)
    transactions = defaultdict(list)
    enqueue_dispatch = []
    for path in paths:
        mode, cycles = json.loads((path / 'complete').read_text())
        protocol = (path / 'app').read_text()
        if 'clock_id(1)' not in protocol:
            raise ValueError(f'No monotonic Wayland presentation clock in {path}')
        stamps = {
            ((hi << 32) + lo) * 10**6 + ns // 1000: refresh
            for hi, lo, ns, refresh, flags in (map(int, match.groups()) for match in PRESENTED.finditer(protocol))
            if flags & 7 == 7 and refresh
        }
        inputs = json_lines(path / 'input')
        if [label for label, _ in inputs] != [label for label, _, _ in sequence(mode)] * cycles:
            raise ValueError(f'Incomplete or wrong input sequence in {path}')
        events = defaultdict(list)
        for kind, *values in json_lines(path / 'probe'):
            events[kind].append(values)
        saves = events['save']
        enqueues = events['enqueue']
        if not saves or any(not success for _, _, success, _, _ in saves + enqueues):
            raise ValueError(f'Missing or failed persistence in {path}')
        for operation in ('save', 'enqueue', 'refill_finish'):
            transactions[operation].extend(end - begin for begin, end, *_ in events[operation])
        transitions = sorted(events['refill'])
        finishes = events['refill_finish']
        frames = [row for row, in events['frame']]
        if not frames or len({row['frame'] for row in frames}) != len(frames):
            raise ValueError(f'Missing or coalesced frames in {path}')
        for (label, sent), row in zip(inputs, frames, strict=True):
            start, end, paint, present = (row[k] for k in ('start', 'end', 'paint', 'present'))
            if state(row) != EXPECTED[label] or present not in stamps or not sent <= start <= end <= present:
                raise ValueError(f'Unmatched presentation or state for {label} in {path}: {row}')
            if mode == 'enqueue':
                finish = next((finish for begin, finish in events['accepted_enqueue']
                               if begin <= sent <= start < finish), None)
                if finish is None:
                    raise ValueError(f'Input and handler did not overlap an accepted enqueue in {path}')
                enqueue_dispatch.append(finish - start)
            if label.startswith('prep-'):
                continue
            handoff = row.get('handoff', 0)
            kind = activity(mode, transitions, finishes, sent, present)
            groups[kind, label].append((
                present - sent, start - sent, end - start - handoff, handoff, row.get('snapshot', 0),
                paint - end if paint <= present else None, present - paint if paint <= present else None,
                present - sent <= 2 * stamps[present] / 1000,
            ))
    print('ms as median/p95: visible, dispatch, handler without handoff, handoff, snapshot, after-paint, presentation')
    for (kind, label), rows in sorted(groups.items()):
        *stages, paints, presentation, within = zip(*rows)
        metrics = '  '.join(stats(col) for col in (*stages, paints, presentation))
        late = paints.count(None)
        print(f'{kind:7} {label:14} n={len(rows):2} {metrics}  within target: {sum(within)}/{len(rows)}'
              + (f'; paint split unavailable: {late}' if late else ''))
    for operation, spans in transactions.items():
        if spans:
            print(f'{operation}: n={len(spans)} median/p95 {stats(spans)} ms')
    if enqueue_dispatch:
        print('Accepted enqueue still running at handler entry: '
              f'median/p95 {stats(enqueue_dispatch)} ms')


def main():
    parser = ArgumentParser(description='Measure isolated Sudoku inputs on the active Hyprland monitor')
    commands = parser.add_subparsers(dest='command', required=True)
    collect = commands.add_parser('record')
    collect.add_argument('package', type=Path)
    collect.add_argument('mode', choices=('idle', 'refill', 'enqueue'))
    collect.add_argument('cycles', type=int, choices=range(1, 31), metavar='1-30')
    collect.add_argument('--state-root', type=Path, default=Path.home())
    collect.add_argument('--strace', action='store_true')
    summary = commands.add_parser('report')
    summary.add_argument('paths', nargs='+', type=Path)
    args = parser.parse_args()
    if args.command == 'record' and args.mode == 'enqueue' and args.cycles != 1:
        collect.error('enqueue mode runs one click; use one cycle')
    report([record(args)] if args.command == 'record' else args.paths)


if __name__ == '__main__':
    main()
