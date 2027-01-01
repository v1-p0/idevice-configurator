# ABOUTME: End-to-end tests that save an unlock token and later remove a forgotten passcode with it.
# ABOUTME: The token is a secret, so the tests also check who can read it and that it is never printed.
from pathlib import Path

import pytest
from commands import run
from simulator import SimulatedIPhone
from system import is_private


@pytest.fixture
def supervised(iphone: SimulatedIPhone) -> SimulatedIPhone:
    run("identity", "create", "home", "--organization", "Home")
    run("supervise", "--identity", "home")
    return iphone


def tokens(home: Path) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and path.suffix == ".token"]


def test_a_forgotten_passcode_is_removed(supervised: SimulatedIPhone, home: Path) -> None:
    saved = run("passcode", "save-token", "--identity", "home")
    (token,) = tokens(home)
    assert token.read_bytes() == b"unlock-token"
    assert is_private(token)
    assert is_private(token.parent)
    assert "unlock-token" not in saved.stdout + saved.stderr.replace("unlock-tokens", "")

    supervised.passcode_set = True
    wrong = run("passcode", "clear", "--identity", "home", "--confirm", "other", code=1)
    assert "--confirm" in wrong.stderr
    assert supervised.passcode_set
    run("passcode", "clear", "--identity", "home", "--confirm", supervised.udid)
    assert not supervised.passcode_set


def test_a_token_is_replaced_but_not_lost(supervised: SimulatedIPhone, home: Path) -> None:
    run("passcode", "save-token", "--identity", "home")
    supervised.passcode_set = True
    assert "Remove the passcode" in run("passcode", "save-token", "--identity", "home", code=1).stderr
    (token,) = tokens(home)
    assert token.read_bytes() == b"unlock-token"
    supervised.passcode_set = False
    supervised.unlock_token = b"second"
    run("passcode", "save-token", "--identity", "home")
    (token,) = tokens(home)
    assert token.read_bytes() == b"second"


def test_without_a_token_the_passcode_stays(supervised: SimulatedIPhone) -> None:
    supervised.passcode_set = True
    result = run("passcode", "clear", "--identity", "home", "--confirm", supervised.udid, code=1)
    assert "no unlock token" in result.stderr
    assert supervised.passcode_set


def test_it_is_not_offered_for_all_devices(supervised: SimulatedIPhone) -> None:
    result = run("--all-devices", "passcode", "clear", "--identity", "home", "--confirm", supervised.udid, code=1)
    assert "--all-devices" in result.stderr
