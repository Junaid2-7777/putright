"""The desk stays quick with thousands of answers. It counts the work of the processor and not the clock, so a busy computer changes nothing."""
import importlib.util
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright import web

made = importlib.util.spec_from_file_location("measure_desk", Path(__file__).parents[1] / "scripts" / "measure_desk.py")
measure_desk = importlib.util.module_from_spec(made)
made.loader.exec_module(measure_desk)


@pytest.mark.parametrize("state", measure_desk.STATES)
def test_four_thousand_answers_take_a_moment(tmp_path, monkeypatch, state):
    """Before, each answer was looked for in the whole list, and this took 4 to 8 seconds."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(web, "carry_on", lambda here: None)
    measure_desk.fill(tmp_path / "ledger.db", 4000, state)
    app = web.create(tmp_path / "ledger.db", library=measure_desk.LIBRARY)
    with TestClient(app, headers={"x-desk-key": app.state.desk_key}) as client:
        began = time.process_time()
        seen = client.get("/api/desk").raise_for_status().json()
        took = time.process_time() - began
    assert len(seen["cells"]) == 4000 and took < 2, f"{took:.1f} seconds"
