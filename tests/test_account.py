import time

import pytest
from fastapi.testclient import TestClient

import account
from account import Account
from app import create_app


class Computer:
    """Udaje Windows: czy jest Firefox, czy użytkownik się zalogował i co uruchomiono."""

    def __init__(self, firefox=True, logins=("ok",), install_works=True):
        self.firefox = "C:/ff/firefox.exe" if firefox else None
        self.logins, self.install_works, self.log = list(logins), install_works, []

    def find(self):
        return self.firefox

    def status(self):
        value = self.logins.pop(0) if len(self.logins) > 1 else self.logins[0]
        if isinstance(value, Exception):
            raise value
        return {"status": value}

    def install(self):
        self.log.append("install")
        if self.install_works:
            self.firefox = "C:/ff/firefox.exe"

    def open_login(self, path):
        self.log.append("login")

    def download_page(self):
        self.log.append("page")

    def account(self, tries=5):
        return Account(self.find, self.status, self.install, self.open_login,
                       self.download_page, pause=0, tries=tries)


def run(computer, act=True, **options):
    who = computer.account(**options)
    who.run(act)
    return who.state


def test_logged_in_user_is_not_bothered():
    computer = Computer()
    assert run(computer) == "ok" and computer.log == []


def test_missing_firefox_is_installed_then_login_opens():
    computer = Computer(firefox=False, logins=["no_browser", "logged_out", "ok"])
    assert run(computer) == "ok" and computer.log == ["install", "login"]


def test_failed_installation_opens_download_page():
    computer = Computer(firefox=False, install_works=False)
    assert run(computer) == "install_failed" and computer.log == ["install", "page"]


def test_locked_cookie_file_is_not_an_error():
    computer = Computer(logins=["logged_out", OSError("zajęty"), "ok"])
    assert run(computer) == "ok"


def test_gives_up_waiting_for_login():
    computer = Computer(logins=["logged_out"])
    assert run(computer, tries=3) == "logged_out" and computer.log == ["login"]


@pytest.mark.parametrize("computer, state", [
    (Computer(firefox=False), "missing"),
    (Computer(logins=["logged_out"]), "logged_out"),
])
def test_silent_start_only_checks(computer, state):
    assert run(computer, act=False) == state and computer.log == []


def test_only_one_run_at_a_time():
    computer = Computer(logins=["logged_out"])
    who = Account(computer.find, computer.status, computer.install, computer.open_login,
                  computer.download_page, pause=0.05, tries=4)
    who.start()
    who.start()
    deadline = time.monotonic() + 3
    while who.state != "logged_out" and time.monotonic() < deadline:
        time.sleep(0.02)
    assert computer.log == ["login"]


def test_winget_installs_polish_firefox(monkeypatch):
    calls = []
    monkeypatch.setattr(account.subprocess, "run", lambda command, **options: calls.append(command))
    account.install_firefox()
    assert calls[0][:5] == ["winget", "install", "--exact", "--id", "Mozilla.Firefox.pl"]


def test_machine_without_winget_does_not_crash(monkeypatch):
    def missing(*args, **options):
        raise FileNotFoundError("winget")
    monkeypatch.setattr(account.subprocess, "run", missing)
    account.install_firefox()


def test_account_api(tmp_path):
    app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                     password_file=tmp_path / "none", settings=tmp_path / "s.json",
                     login_status=lambda: {"browser": "firefox", "status": "ok"})
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        assert c.get("/account").json() == {"state": "off"}  # Linux i testy: nic się nie dzieje
        assert c.post("/account").status_code == 404
        started = []
        app.state.account = type("A", (), {"state": "waiting", "start": lambda self, act=True: started.append(act)})()
        assert c.get("/account").json() == {"state": "waiting"}
        assert c.post("/account").status_code == 202 and started == [True]
