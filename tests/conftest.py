"""No test may reach a model provider, whatever key this computer holds. Set before putright is imported, because a .env file never overrides what is set."""
import os
import tempfile
from pathlib import Path

os.environ["ADAPTION_API_KEY"] = "no-key-in-tests"
os.environ["FI_API_KEY"] = os.environ["FI_SECRET_KEY"] = ""  # and no trace or evaluation of a test goes to Future AGI
os.environ["PUTRIGHT_CLOUD_CHECK"] = os.environ["PUTRIGHT_COMMIT"] = os.environ["PUTRIGHT_KEEP_DAYS"] = os.environ["PUTRIGHT_CONTACT"] = ""  # what an operator chose for their own computer
os.environ["PUTRIGHT_BASE_URL"] = "http://127.0.0.1:9/v1"
HERE = Path(tempfile.mkdtemp(prefix="putright-tests-"))
os.environ["PUTRIGHT_PACE"] = str(HERE / "pace.db")  # else the tests stand in line behind a run that is going on

from putright import tracing  # noqa: E402

tracing.TRACES = HERE / "traces.jsonl"  # before web.py takes it as its default. Else a test that deletes an answer goes through the runs that this computer has kept
