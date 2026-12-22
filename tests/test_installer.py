from pathlib import Path

import config
import tray

ISS = Path(__file__).resolve().parents[1] / "installer" / "yt-audio.iss"


def test_installer_waits_for_running_app():
    # inna nazwa w skrypcie = instalator podmienia pliki działającej aplikacji
    assert f"AppMutex={tray.MUTEX}\n" in ISS.read_text(encoding="utf-8-sig")


def test_build_script_does_not_cut_native_output():
    # "program.exe | Select-Object -First 1" przerywa program i daje $LASTEXITCODE -1
    script = (ISS.parent / "build.ps1").read_text()
    assert not [line for line in script.splitlines()
                if line.lstrip().startswith("&") and "Select-Object -First" in line]


def test_installer_has_the_app_version_and_date():
    script = ISS.read_text(encoding="utf-8-sig")
    assert (config.VERSION, config.RELEASED) == ("1.6.0", "2026-12-22")
    assert f'#define AppVersion "{config.VERSION}"\n' in script
    assert f'#define AppDate "{config.RELEASED}"\n' in script
