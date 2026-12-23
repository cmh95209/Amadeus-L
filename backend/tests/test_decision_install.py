"""Offline tests. Only synthetic archives and temporary model files."""
import hashlib
import io
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

import api
import builtin_server
import decision_install as di
import decision_server as server


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("AMADEUS_DECISION_HOME", raising=False)
    monkeypatch.setattr(server, "_builtin_config", lambda: {})
    monkeypatch.setattr(server, "load_choice", lambda: "off")
    monkeypatch.setattr(server, "apply", Mock())
    monkeypatch.setattr(di, "_status", dict(state="idle", percent=0))
    monkeypatch.setattr(di, "MODEL_BYTES", 4)
    monkeypatch.setattr(di, "MODEL_SHA", hashlib.sha256(b"data").hexdigest())
    return server.home()


def response(body):
    stream = io.BytesIO(body)
    stream.geturl = lambda: "https://example.invalid/model"
    return stream


def test_reuse_without_touching_chat_runtime(home, monkeypatch):
    exe = home.parent / server._exe_name()
    exe.write_bytes(b"chat")
    cfg = dict(server_exe=str(exe), server_ok=True, llama_release=di.RELEASE)
    monkeypatch.setattr(server, "_builtin_config", lambda: cfg)
    assert not server.installed()
    monkeypatch.setattr(di.urllib.request, "urlopen", lambda *a, **kw: response(b"data"))
    di._install()
    assert server.installed()
    assert server.exe_path("card") == server.exe_path("processor") == exe
    assert not di.runtime_dir(home).exists()
    assert exe.read_bytes() == b"chat"
    server.apply.assert_called_once_with("off")
    cfg["llama_release"] = "b11400"
    assert not server.installed()


def test_cloud_runtime_and_retry(home, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(server._exe_name(), b"server")
    body = buf.getvalue()
    asset = dict(name="server.zip", bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
    monkeypatch.setattr(di, "package", lambda: asset)
    replies = iter([body, b"oops", b"data"])
    monkeypatch.setattr(di.urllib.request, "urlopen", lambda *a, **kw: response(next(replies)))
    access = di.os.access
    monkeypatch.setattr(di.os, "access", lambda path, mode, **kw:
                        True if Path(path).name == server._exe_name() else access(path, mode, **kw))
    di._worker()
    assert di.status()["state"] == "failed"
    assert not server.model_path().exists()
    assert not list(home.glob(".install-*"))
    server.apply.assert_not_called()
    di._worker()
    assert di.status()["state"] == "done"
    assert server.installed()
    assert server.model_path().read_bytes() == b"data"


@pytest.mark.parametrize("body", [b"", b"short", b"bad!"])
def test_corrupt_download(home, monkeypatch, body):
    monkeypatch.setattr(di.urllib.request, "urlopen", lambda *a, **kw: response(body))
    with pytest.raises(ValueError):
        di._fetch("https://example.invalid", home.parent / "part", 4, di.MODEL_SHA, 0, 99)


def test_local_post_only_and_single_worker(home, monkeypatch):
    client = api.application.test_client()
    url = "/decisionModel/download"
    headers = {"Origin": "http://127.0.0.1:5173"}
    payload = {"action": "install"}
    fake = Mock()
    monkeypatch.setattr(di.threading, "Thread", fake)
    monkeypatch.setattr(di, "package", lambda: True)
    assert client.post(url, json=payload).status_code == 403
    assert client.post(url, json=payload, headers={**headers, "X-Forwarded-For": "192.0.2.1"}).status_code == 403
    assert client.post(url, json={"url": "other"}, headers=headers).status_code == 400
    fake.assert_not_called()
    for _ in range(2):
        assert client.post(url, json=payload, headers=headers).get_json()["state"] == "downloading"
    fake.return_value.start.assert_called_once()


def test_vulkan_vision_uses_processor():
    cfg = {"llama_release": di.RELEASE, "build": "vulkan", "tier": "16+"}
    assert not builtin_server.vision_on_card(cfg, (0, 24))[0]
