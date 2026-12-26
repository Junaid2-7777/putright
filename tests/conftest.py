"""No test may reach a model provider, whatever key this computer holds. Set before putright is imported, because a .env file never overrides what is set."""
import os
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

os.environ["ADAPTION_API_KEY"] = "no-key-in-tests"
os.environ["FI_API_KEY"] = os.environ["FI_SECRET_KEY"] = ""  # and no trace or evaluation of a test goes to Future AGI
os.environ["PUTRIGHT_CLOUD_CHECK"] = os.environ["PUTRIGHT_COMMIT"] = os.environ["PUTRIGHT_KEEP_DAYS"] = os.environ["PUTRIGHT_CONTACT"] = os.environ["PUTRIGHT_MOST_REPAIRS"] = ""  # what an operator chose for their own computer


def nobody_at_home() -> str:
    """An address of a provider that hangs up at once. Windows needs two seconds to find out that a port is closed, and a test may ask twelve times."""
    door = socket.create_server(("127.0.0.1", 0))

    def hang_up():
        while True:
            door.accept()[0].close()

    threading.Thread(target=hang_up, daemon=True).start()
    return f"http://127.0.0.1:{door.getsockname()[1]}/v1"


os.environ["PUTRIGHT_BASE_URL"] = nobody_at_home()
_begin = subprocess.Popen.__init__


def _with_the_empty_ones(self, *args, env=None, **more):
    """Windows drops a setting that is empty on the way to another program. That program would then take the real key out of .env and ask Future AGI."""
    _begin(self, *args, env=dict(os.environ) if env is None else env, **more)


subprocess.Popen.__init__ = _with_the_empty_ones
HERE = Path(tempfile.mkdtemp(prefix="putright-tests-"))
os.environ["PUTRIGHT_PACE"] = str(HERE / "pace.db")  # else the tests stand in line behind a run that is going on
os.environ["PUTRIGHT_PER_MINUTE"], os.environ["PUTRIGHT_TOKENS_PER_MINUTE"] = "100000", "1000000000"  # and nobody waits a minute for a provider that is not there

from putright import tracing  # noqa: E402

tracing.TRACES = HERE / "traces.jsonl"  # before web.py takes it as its default. Else a test that deletes an answer goes through the runs that this computer has kept


@pytest.fixture(autouse=True)
def settings_stay_as_they_were():
    """A script that sets one of its own, such as measure_attacks.py --no-cloud, may not set it for the tests that come after it."""
    before = {name: value for name, value in os.environ.items() if name.startswith(("PUTRIGHT_", "FI_", "ADAPTION_"))}
    yield
    for name in [n for n in os.environ if n.startswith(("PUTRIGHT_", "FI_", "ADAPTION_")) and n not in before]:
        del os.environ[name]
    os.environ.update(before)


@pytest.fixture(autouse=True)
def nobody_leaves_the_recorder_on():
    """It is one for the whole program, so every test after it would write traces. A test that starts the server sets web.start_tracing to a stand-in."""
    before = tracing._started
    yield
    assert tracing._started == before, "This test turned the recorder on, and it stays on for the tests that come after it."
