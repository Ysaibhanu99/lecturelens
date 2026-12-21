from unittest.mock import Mock

import pytest

from app import desktop


def test_desktop_owns_and_closes_only_its_server(monkeypatch):
    probe = Mock()
    monkeypatch.setattr(desktop, "HTTPConnection", lambda *a, **kw: probe)
    make_server = Mock()
    monkeypatch.setattr(desktop, "make_server", make_server)
    monkeypatch.setattr(desktop, "create_app", lambda: "workspace")
    probe.request.side_effect = ConnectionRefusedError
    with desktop.workspace() as url:
        assert url == "http://127.0.0.1:5000"
    make_server.assert_called_once_with("127.0.0.1", 5000, "workspace", threaded=True)
    make_server.return_value.shutdown.assert_called_once()
    make_server.return_value.server_close.assert_called_once()
    probe.request.side_effect = None
    response = probe.getresponse.return_value
    response.status = 200
    response.read.return_value = b"LectureLens"
    with desktop.workspace() as reused:
        assert reused == url
    response.read.return_value = b"Other"
    with pytest.raises(RuntimeError, match="Port 5000"), desktop.workspace():
        pytest.fail("Should not open a different server")
    assert make_server.call_count == 1


def test_desktop_single_instance_and_profile(tmp_path, monkeypatch):
    import webview
    from contextlib import nullcontext

    monkeypatch.setattr(desktop, "DATABASE", tmp_path / "test.db")
    monkeypatch.setattr(desktop, "workspace", lambda: nullcontext("http://127.0.0.1:5000"))
    monkeypatch.setattr(webview, "create_window", Mock())
    monkeypatch.setattr(webview, "start", Mock())
    with desktop.FileLock(tmp_path / "desktop.lock"), pytest.raises(desktop.Timeout):
        desktop.launch()
    webview.start.assert_not_called()
    desktop.launch()
    assert desktop.ICON.is_file()
    webview.start.assert_called_once_with(gui="edgechromium", private_mode=False,
                                         storage_path=str(tmp_path / "webview"), icon=str(desktop.ICON))
