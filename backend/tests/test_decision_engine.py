# -*- coding: utf-8 -*-
"""Offline checks for the decision model's client (backend/decision_engine.py).

A tiny local HTTP server plays llama-server's /v1/systemone. Covers: a good
answer (ask / choose / yes_no, dict and list forms), a timeout, bad JSON and
malformed answers, the server not ready, the cache, never raising, and that
the log names only keys and numbers - never message text.
"""
import http.server
import json
import sys
import threading
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import decision_engine as engine  # noqa: E402
import decision_server  # noqa: E402

SECRET_STATE = "User (newest message): look at the zebra painting SECRETWORD again"
SECRET_DESC = "Picture sent in this chat: a SECRETDESC zebra painting"


class _Fake:
    mode = "good"     # good | slow | badjson | malformed
    hits = 0
    last_body = None


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        _Fake.hits += 1
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Fake.last_body = body
        if _Fake.mode == "slow":
            time.sleep(0.6)
        if _Fake.mode == "badjson":
            out = b"this is not json"
        else:
            answers = {}
            for qid, q in body["questions"].items():
                if q["type"] == "choice":
                    keys = list(q["criteria"])
                    probs = {k: (0.82 if i == 0 else 0.18 / max(1, len(keys) - 1))
                             for i, k in enumerate(keys)}
                    answers[qid] = {"type": "choice", "choice": keys[0], "probabilities": probs,
                                    "confidence": 0.7}
                elif q["type"] == "noul":
                    answers[qid] = {"type": "noul", "noul": 0.4}
                else:
                    answers[qid] = {"type": "score", "score": 1.5}
            if _Fake.mode == "malformed":
                for a in answers.values():
                    a.pop("probabilities", None)
                    a.pop("noul", None)
            out = json.dumps({"answers": answers}).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        except OSError:
            pass

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(autouse=True)
def ready(server, monkeypatch):
    _Fake.mode, _Fake.hits, _Fake.last_body = "good", 0, None
    engine.clear_cache()
    monkeypatch.setattr(decision_server, "url", lambda: server)
    monkeypatch.setattr(decision_server, "device", lambda: "processor")
    monkeypatch.setattr(decision_server, "state", lambda: "ready")
    yield


def _pick():
    return {"pick": {"type": "choice", "instructions": "Which file?",
                     "criteria": {"file_1": SECRET_DESC, "none": "not about a file"}},
            "look": {"type": "noul", "instructions": "Look again?"}}


def test_good_answer_ask_choose_yes_no(capsys):
    assert engine.available()
    a = engine.ask(SECRET_STATE, _pick())
    assert a["pick"]["choice"] == "file_1"
    assert a["look"]["noul"] == pytest.approx(0.4)
    assert engine.choose(SECRET_STATE, {"file_1": SECRET_DESC}, "not about a file") == \
        ("file_1", pytest.approx(0.82))
    assert _Fake.last_body["questions"]["pick"]["criteria"]["none"] == "not about a file"
    assert engine.yes_no(SECRET_STATE, "Is it about a picture?") == pytest.approx(0.4)
    out = capsys.readouterr().out
    assert "[Amadeus] Recall judge: file_1 p=0.82, look p=0.40" in out


def test_list_form_keeps_order():
    qs = [{"type": "noul", "instructions": "A?"},
          {"type": "choice", "instructions": "B?", "criteria": {"x": None, "none": None}}]
    a = engine.ask("User: hi", qs)
    assert isinstance(a, list) and a[0]["noul"] == pytest.approx(0.4) and a[1]["choice"] == "x"


def test_timeout_returns_none(capsys):
    _Fake.mode = "slow"
    assert engine.ask(SECRET_STATE, _pick(), timeout=0.1) is None
    assert "skipped (timeout)" in capsys.readouterr().out


def test_device_timeout(monkeypatch):
    monkeypatch.setattr(decision_server, "device", lambda: "card")
    assert engine._timeout() == engine.TIMEOUT_CARD_S
    monkeypatch.setattr(decision_server, "device", lambda: "processor")
    assert engine._timeout() == engine.TIMEOUT_PROCESSOR_S


def test_bad_json_and_malformed(capsys):
    _Fake.mode = "badjson"
    assert engine.ask(SECRET_STATE, _pick()) is None
    _Fake.mode = "malformed"
    assert engine.ask(SECRET_STATE, _pick()) is None
    assert engine.choose(SECRET_STATE, {"file_1": SECRET_DESC}, "none") is None
    assert engine.yes_no(SECRET_STATE, "Q?") is None
    assert "skipped (error)" in capsys.readouterr().out


def test_not_ready(monkeypatch, capsys):
    monkeypatch.setattr(decision_server, "url", lambda: None)
    monkeypatch.setattr(decision_server, "state", lambda: "loading")
    assert not engine.available()
    assert engine.ask(SECRET_STATE, _pick()) is None
    assert "skipped (not ready)" in capsys.readouterr().out
    # Off by choice: quietly None (no log line on every message).
    monkeypatch.setattr(decision_server, "state", lambda: "off")
    assert engine.choose(SECRET_STATE, {"file_1": SECRET_DESC}, "none") is None
    assert capsys.readouterr().out == ""
    assert _Fake.hits == 0


def test_cache_hit_costs_one_call():
    a = engine.ask(SECRET_STATE, _pick())
    a["pick"]["choice"] = "changed by the caller"
    b = engine.ask(SECRET_STATE, _pick())
    assert _Fake.hits == 1
    assert b["pick"]["choice"] == "file_1"
    engine.ask(SECRET_STATE + " more", _pick())
    assert _Fake.hits == 2


def test_off_disables_a_cached_decision(monkeypatch):
    assert engine.ask(SECRET_STATE, _pick()) is not None
    monkeypatch.setattr(decision_server, "url", lambda: None)
    monkeypatch.setattr(decision_server, "state", lambda: "off")
    assert engine.ask(SECRET_STATE, _pick()) is None
    assert _Fake.hits == 1


def test_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(engine, "CACHE_SIZE", 3)
    for i in range(6):
        engine.yes_no(f"User: {i}", "Q?")
    assert len(engine._cache) == 3


def test_long_state_keeps_its_end(monkeypatch):
    monkeypatch.setattr(engine, "MAX_STATE_CHARS", 50)
    engine.yes_no("x" * 500 + "NEWEST", "Q?")
    assert len(_Fake.last_body["state"]) == 50
    assert _Fake.last_body["state"].endswith("NEWEST")


def test_never_raises(monkeypatch):
    def boom():
        raise RuntimeError("broken")
    assert engine.ask(SECRET_STATE, {"q": {"type": "nonsense"}}) is None
    assert engine.ask(SECRET_STATE, "not questions") is None
    assert engine.ask({1, 2}, _pick()) is None       # a state that is not JSON
    assert engine.choose(SECRET_STATE, None) is None
    monkeypatch.setattr(decision_server, "url", boom)
    assert engine.available() is False
    assert engine.ask(SECRET_STATE, _pick()) is None
    assert engine.choose(SECRET_STATE, {"file_1": SECRET_DESC}, "none") is None
    assert engine.yes_no(SECRET_STATE, "Q?") is None
    monkeypatch.setattr(decision_server, "url", lambda: "http://127.0.0.1:1")
    assert engine.ask(SECRET_STATE + "x", _pick(), timeout=0.5) is None


def test_no_message_text_in_logs(capsys):
    engine.ask(SECRET_STATE, _pick())
    engine.choose(SECRET_STATE, {"file_1": SECRET_DESC}, "not about a file")
    engine.yes_no(SECRET_STATE, "Is SECRETQUESTION about a file?")
    _Fake.mode = "slow"
    engine.ask(SECRET_STATE + "!", _pick(), timeout=0.1)
    _Fake.mode = "badjson"
    engine.ask(SECRET_STATE + "?", _pick())
    out = capsys.readouterr().out
    assert "Recall judge" in out
    for secret in ("SECRETWORD", "SECRETDESC", "SECRETQUESTION", "zebra"):
        assert secret not in out
