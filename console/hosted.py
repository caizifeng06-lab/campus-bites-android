"""WSGI entry point for a dedicated admin demo worker (one isolated state only)."""
from contextlib import ExitStack
import atexit
import os
from pathlib import Path

if __package__:
    from . import connected_service, gateway
else:
    import connected_service
    import gateway

# Never import this into the mobile process: its demo meal clock is process-wide.
with ExitStack() as resources:
    db = resources.enter_context(connected_service.demo_clock(Path(os.environ["CB_CONSOLE_STATE"])))
    application = gateway.make_app(db)
    atexit.register(resources.pop_all().close)
