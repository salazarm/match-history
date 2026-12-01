"""In-process publication notifications; subscribers never read partially written matches."""

from contextlib import contextmanager
from pathlib import Path
from queue import Full, Queue
from threading import Lock

_lock = Lock()
_subscribers = {}


@contextmanager
def subscribe(path):
    key = str(Path(path).resolve())
    queue = Queue(maxsize=1)
    with _lock:
        _subscribers.setdefault(key, set()).add(queue)
    try:
        yield queue
    finally:
        with _lock:
            _subscribers[key].remove(queue)
            if not _subscribers[key]:
                del _subscribers[key]


def published(path):
    path = Path(path).resolve()
    with _lock:
        queues = set(_subscribers.get(str(path), ())) | set(
            _subscribers.get(str(path.parent / "*"), ())
        )
        for queue in queues:
            try:
                queue.put_nowait(True)
            except Full:
                pass
