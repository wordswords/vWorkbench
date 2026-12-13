"""Record elapsed wall time for release steps, including failed steps."""

from contextlib import contextmanager
from time import monotonic


@contextmanager
def timed(name, records=None):
    start = monotonic()
    status = 'failed'
    try:
        yield
        status = 'ok'
    finally:
        seconds = round(monotonic() - start, 3)
        if records is not None:
            records[name] = {'seconds': seconds, 'status': status}
        print(f'Timing {name}: {seconds:.3f}s ({status})', flush=True)
