from pathlib import Path
import os
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

def until(test):
    deadline = monotonic() + 45
    while monotonic() < deadline:
        result = test()
        if result:
            return result
        sleep(0.025)
    raise RuntimeError('test did not reach its synchronization point')

def verify(root):
    with TemporaryDirectory(prefix='inv-lock-') as directory:
        folder = Path(directory)
        queue = folder / 'cpu.queue'
        orders = folder / 'orders'
        release = folder / 'release'
        env = dict(os.environ, JUNQI_CPU_LOCK_DIR=directory)
        wrapper = [sys.executable, (root / 'tools/cpu_lock.py'), '--', sys.executable, __file__]
        holder = subprocess.Popen(wrapper+[str(release)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        processes = []
        try:
            until(lambda: (folder/'cpu.lock'/'owner.json').exists())
            with subprocess.Popen([sys.executable, '-c', 'pass']) as departed:
                departed.wait()
                dead = queue / f'{0:020d}-{departed.pid}'
            dead.touch()
            arrivals = list(range(3))
            Random(4103).shuffle(arrivals)
            tickets = []
            for label in arrivals:
                child = subprocess.Popen(wrapper+[str(orders),str(label)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                processes.append(child)
                ticket = until(lambda: next(iter(queue.glob(f'*-{child.pid}')),None))
                tickets.append((ticket.name,label))
                # Stagger the real ten-second retries so successors can acquire in their first retry.
                sleep(1.0)
            release.touch()
            for child in [holder,*processes]:
                assert child.wait(timeout=45)==0
            expected = [str(label) for _,label in sorted(tickets)]
            assert expected == list(map(str, arrivals)), "ticket order differs from queue arrival order"
            actual = orders.read_text().splitlines()
            assert actual==expected and not dead.exists(), f'expected {expected} acquired {actual} dead_remains={dead.exists()}'
            print(f'cpu_lock queue={expected} acquired={actual} dead ticket removed')
        finally:
            release.touch()
            for child in [holder,*processes]:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=5)

if __name__ == '__main__':
    if len(sys.argv)==2:
        until(Path(sys.argv[1]).exists)
    elif len(sys.argv)==3:
        with Path(sys.argv[1]).open('a') as file:
            print(sys.argv[2], file=file)
    else:
        verify(Path(__file__).resolve().parents[2])
