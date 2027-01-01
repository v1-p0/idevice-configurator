# ABOUTME: End-to-end tests of an update from iphone-supervisor: the installed command finds the former data.
# ABOUTME: They make the data with the command itself, then give its folder the former name.
from pathlib import Path

from commands import run


def test_the_command_finds_the_identities_of_the_former_name(home: Path) -> None:
    run("identity", "create", "home", "--organization", "My Home")
    current, former = home / "data/idevice-configurator", home / "data/iphone-supervisor"
    key = (current / "identities/home.pem").read_bytes()
    current.rename(former)
    result = run("identity", "list")
    assert "My Home" in result.stdout
    assert result.stderr == ""
    assert (current / "identities/home.pem").read_bytes() == key
    assert not former.exists()


def test_the_command_says_that_there_are_two_folders(home: Path) -> None:
    (home / "data/iphone-supervisor").mkdir(parents=True)
    run("identity", "create", "home", "--organization", "My Home")
    (home / "data/iphone-supervisor").mkdir()
    result = run("identity", "list")
    assert "My Home" in result.stdout
    assert str(home / "data/iphone-supervisor") in result.stderr


def test_the_help_moves_nothing(home: Path) -> None:
    former = home / "data/iphone-supervisor"
    former.mkdir(parents=True)
    run("--help")
    assert former.is_dir()
