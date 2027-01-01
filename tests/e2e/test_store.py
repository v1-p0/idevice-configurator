# ABOUTME: End-to-end tests of the App Store commands, with a stand-in for the outside program ipatool.
# ABOUTME: They cannot prove that Apple accepts a sign-in or a download.
import json
from pathlib import Path

import pytest
from commands import install_fake_ipatool, run
from system import is_private


@pytest.fixture
def calls(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    del home
    return install_fake_ipatool(tmp_path / "bin", monkeypatch)


def test_apps_are_searched(calls: Path) -> None:
    found = json.loads(run("--json", "store", "search", "--", "-notes app").stdout)
    assert found == [
        {"identifier": "com.example.free", "name": "<b>Free</b>", "version": "1.0", "price": 0},
        {"identifier": "com.example.paid", "name": "Paid", "version": "2.0", "price": 4.99},
    ]
    assert calls.read_text(encoding="utf-8").strip().endswith("-- -notes app")


def test_an_app_is_downloaded(calls: Path, tmp_path: Path) -> None:
    file = tmp_path / "app.ipa"
    run("store", "download", "com.example.free", file)
    assert file.read_bytes().startswith(b"PK")
    assert is_private(file)
    assert "--purchase" not in calls.read_text(encoding="utf-8")
    assert "already exists" in run("store", "download", "com.example.free", file, code=1).stderr
    run("store", "download", "com.example.free", tmp_path / "second.ipa", "--purchase")
    assert "--purchase" in calls.read_text(encoding="utf-8")


def test_a_missing_sign_in_says_what_to_do(calls: Path, tmp_path: Path) -> None:
    calls.with_name("calls.signed-out").touch()
    assert "ipatool auth login" in run("store", "search", "notes", code=1).stderr
    file = tmp_path / "app.ipa"
    run("store", "download", "com.example.free", file, code=1)
    assert not file.exists()


def test_a_missing_program_says_what_to_do(home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    del home
    monkeypatch.setenv("PATH", str(tmp_path))
    assert "Install ipatool" in run("store", "search", "notes", code=1).stderr
