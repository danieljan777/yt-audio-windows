import subprocess
import sys

import pytest

import updater

DAY = 24 * 3600


class Pip:
    """Udaje pip; fail = nazwa polecenia, które ma się nie udać."""

    def __init__(self, fail=None, error=None):
        self.calls, self.fail, self.error = [], fail, error

    def __call__(self, args, timeout):
        self.calls.append((args[0], timeout))
        if args[0] == self.fail:
            raise self.error


@pytest.fixture
def state(tmp_path):
    return tmp_path / "data" / "update.json"


def test_updates_once_a_week(state):
    pip = Pip()
    updater.update_if_due(state, now=1000 * DAY, pip=pip)
    updater.update_if_due(state, now=1006 * DAY, pip=pip)
    assert [c[0] for c in pip.calls] == ["download", "install"]
    updater.update_if_due(state, now=1008 * DAY, pip=pip)
    assert len(pip.calls) == 4


def test_install_is_never_interrupted(state):
    # przerwana instalacja zostawiłaby aplikację bez yt-dlp
    pip = Pip()
    updater.update_if_due(state, now=0, pip=pip)
    timeouts = dict(pip.calls)
    assert timeouts["download"] and timeouts["install"] is None


@pytest.mark.parametrize("error", [
    subprocess.CalledProcessError(1, "pip"), subprocess.TimeoutExpired("pip", 1), OSError("brak pip")])
def test_no_network_does_not_block_start_and_is_retried(state, error):
    pip = Pip("download", error)
    updater.update_if_due(state, now=0, pip=pip)
    updater.update_if_due(state, now=1, pip=pip)
    assert [c[0] for c in pip.calls] == ["download", "download"]


def test_update_can_be_requested(state):
    pip = Pip()
    updater.update_if_due(state, now=0, pip=pip)
    updater.request_update(state)
    updater.update_if_due(state, now=1, pip=pip)
    assert len(pip.calls) == 4


def test_clock_moved_back_does_not_stop_updates(state):
    pip = Pip()
    updater.update_if_due(state, now=1000 * DAY, pip=pip)
    updater.update_if_due(state, now=10 * DAY, pip=pip)
    assert len(pip.calls) == 4


def test_damaged_state_means_update(state):
    state.parent.mkdir()
    state.write_text("{")
    pip = Pip()
    updater.update_if_due(state, now=0, pip=pip)
    assert pip.calls


def test_launcher_does_not_load_yt_dlp_before_update():
    # Windows nie pozwala podmienić plików załadowanych przez działający program
    code = "import sys, tray, updater; sys.exit('yt_dlp' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
