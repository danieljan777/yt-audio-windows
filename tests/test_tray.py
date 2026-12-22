import socket
import sys
import threading
import time

import pytest

import tray
from app import create_app


@pytest.fixture
def sock():
    s = tray.claim_port(0)  # 0 = dowolny wolny port
    yield s
    s.close()


@pytest.fixture
def make_app(tmp_path):
    def _make(download=lambda urls, progress: 0):
        return create_app(download, tmp_path / "jobs.db", stream_seconds=0,
                          password_file=tmp_path / "none", settings=tmp_path / "s.json",
                          login_status=lambda: {"browser": None, "status": "off"})
    return _make


def port(s):
    return s.getsockname()[1]


def test_port_can_be_claimed_only_once(sock):
    assert tray.claim_port(port(sock)) is None


def test_port_is_not_visible_in_network(sock):
    assert sock.getsockname()[0] == "127.0.0.1"


def test_running_copy_is_recognised_and_stops(sock, make_app):
    number = port(sock)
    server = tray.Background(make_app(), sock)
    server.start()
    assert tray.is_running(number)
    assert server.stop(timeout=10)
    assert not tray.is_running(number, wait=0)


def test_other_program_on_port_is_not_our_app():
    with socket.create_server(("127.0.0.1", 0)) as other:
        assert not tray.is_running(port(other), wait=0)


def test_quit_does_not_wait_for_long_download(sock, make_app):
    server = tray.Background(make_app(lambda urls, progress: time.sleep(3) or 0), sock)
    server.start()
    server.app.state.queue.submit("https://youtu.be/a")
    time.sleep(0.2)
    begin = time.monotonic()
    assert not server.stop(timeout=0.5)
    assert time.monotonic() - begin < 2
    assert server.stop(timeout=10)  # posprzątaj wątek po teście


def test_output_goes_to_log_without_console(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)  # tak działa pythonw.exe
    monkeypatch.setattr(sys, "stderr", None)
    tray.redirect_output(tmp_path / "logs" / "app.log")
    print("zażółć")
    sys.stderr.write("błąd\n")
    assert (tmp_path / "logs" / "app.log").read_text(encoding="utf-8") == "zażółć\nbłąd\n"


def test_program_with_other_protocol_is_not_our_app():
    with socket.create_server(("127.0.0.1", 0)) as other:
        def answer():
            connection, _ = other.accept()
            with connection:
                connection.recv(1000)
                connection.sendall(b"220 smtp gotowy\r\n")
        threading.Thread(target=answer, daemon=True).start()
        assert not tray.is_running(port(other), wait=30)
