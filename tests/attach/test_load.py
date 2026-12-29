"""The plugins, skills and global rules an overlay keeps Claude Code from loading: the fold, the
entries it asks for, and what `attach`, `attach --check`, `detach` and `doctor` make of them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from drybag import fsops
from drybag.attach.check import check
from drybag.attach.load import BAD_LEDGER, fold_load, read_load_ledger, settings
from drybag.attach.write import attach, detach
from drybag.binding import LOAD_LEDGER_FILE, common_directory
from drybag.config.plates import Plate, PlateKind
from drybag.errors import Failure
from tests.attach.test_write import SETTINGS, _attachable
from tests.runners import Recorder, claude_code

EVERYTHING = {"plugins": {"*": "off"}, "skills": {"*": "off"}, "rules": "off"}


@pytest.fixture
def home() -> Path:
    """The machine owner's Claude Code directory, under the `HOME` every test runs with."""
    home = Path.home()
    claude = home / ".claude"
    for skill in ("tidy", "graph", "synced"):
        (claude / "skills" / skill).mkdir(parents=True)
        if skill != "synced":
            (claude / "skills" / skill / "SKILL.md").write_text("", "utf-8")
    plugins = {"a@m": True, "b@m": True, "gone@m": False, "drybag@drybag": True}
    (claude / "settings.json").write_text(json.dumps({"enabledPlugins": plugins}), "utf-8")
    return home


def _whole(home: Path) -> dict[str, object]:
    """What `EVERYTHING` puts into the settings file; measured on Claude Code 2.1.358."""
    return {
        "claudeMdExcludes": [f"{home}/.claude/CLAUDE.md", f"{home}/.claude/rules/**"],
        "disableBundledSkills": True,
        "enabledPlugins": {"a@m": False, "b@m": False},
        "skillOverrides": {"graph": "off", "tidy": "off"},
        "syncClaudeAiPlugins": False,
        "syncClaudeAiSkills": False,
    }


def _load(store: Path, body: object, plate: str = "common") -> None:
    path = store.parents[2] / plate / "claude" / "load.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body), "utf-8")


def _settings(root: Path) -> dict[str, Any]:
    path = root / SETTINGS
    held: dict[str, Any] = json.loads(path.read_text("utf-8")) if path.exists() else {}
    return held


def _loading(root: Path, home: Path) -> dict[str, Any]:
    """The settings file's keys this module is about."""
    return {key: value for key, value in _settings(root).items() if key in _whole(home)}


def _plate(tmp_path: Path, name: str, body: object) -> Plate:
    directory = tmp_path / name
    (directory / "claude").mkdir(parents=True)
    (directory / "claude" / "load.json").write_text(json.dumps(body), "utf-8")
    return Plate(PlateKind.COMMON, name, directory)


def test_the_last_plates_word_wins_name_by_name(tmp_path: Path, home: Path) -> None:
    first = _plate(tmp_path, "one", {"plugins": {"*": "off", "x@m": "off"}, "rules": "off"})
    later = _plate(tmp_path, "two", {"plugins": {"a@m": "on", "x@m": "on"}, "rules": "on"})
    asked = settings(fold_load([first, later]), home)
    assert asked == (("enabledPlugins", "b@m"), ("syncClaudeAiPlugins", ""))


def test_drybags_own_plugin_goes_only_by_name(tmp_path: Path, home: Path) -> None:
    rest = _plate(tmp_path, "one", {"plugins": {"*": "off"}})
    named = _plate(tmp_path, "two", {"plugins": {"drybag@drybag": "off"}})
    assert ("enabledPlugins", "drybag@drybag") not in settings(fold_load([rest]), home)
    assert settings(fold_load([named]), home) == (("enabledPlugins", "drybag@drybag"),)


def test_a_value_the_file_does_not_take_is_a_note_and_nothing_changes(tmp_path: Path) -> None:
    body = {"plugins": {"a@m": False}, "skills": "off", "rules": "Off", "hooks": "off"}
    fold = fold_load([_plate(tmp_path, "one", body)])
    assert (len(fold.notes), fold.usable) == (4, False)


def test_attach_writes_every_switch_and_detach_leaves_what_was_there(
    tmp_path: Path, home: Path
) -> None:
    root, store, machine = _attachable(tmp_path)
    before = {"sandbox": {"enabled": True}, "enabledPlugins": {"mine@m": False}}
    (root / SETTINGS).parent.mkdir(exist_ok=True)
    (root / SETTINGS).write_text(json.dumps(before), "utf-8")
    _load(store, EVERYTHING)
    runner = Recorder(on_call=claude_code(root))
    data = check(root, store=store, machine=machine).data
    assert "enabledPlugins: a@m" in data["load_off"] and "disableBundledSkills" in data["load_off"]
    attached = attach(root, store=store, machine=machine, runner=runner)
    held = _loading(root, home)
    overlay = [name for name in held["enabledPlugins"] if name.startswith("overlay-")]
    # The overlay's own plugin stays on beside the ones switched off.
    assert [held["enabledPlugins"].pop(name) for name in overlay] == [True]
    assert held["enabledPlugins"].pop("mine@m") is False
    assert held == _whole(home)
    assert len(attached.load_off) == 9
    again = attach(root, store=store, machine=machine, runner=runner)
    assert (again.load_off, again.load_back) == ((), ())
    assert len(detach(root, runner=runner).load_back) == 9
    left = _settings(root)
    assert {key: left[key] for key in before} == before and not set(_whole(home)) & (
        set(left) - set(before)
    )
    assert not (common_directory(root) / LOAD_LEDGER_FILE).exists()


def test_what_the_overlay_no_longer_switches_off_loads_again(tmp_path: Path, home: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, EVERYTHING)
    attach(root, store=store, machine=machine, runner=Recorder())
    _load(store, {"skills": {"tidy": "off"}})
    attached = attach(root, store=store, machine=machine, runner=Recorder())
    assert _loading(root, home) == {"skillOverrides": {"tidy": "off"}}
    assert (attached.load_off, len(attached.load_back)) == ((), 8)
    assert read_load_ledger(root) == (("skillOverrides", "tidy"),)


def test_an_entry_the_owner_wrote_is_never_changed_or_taken_back(
    tmp_path: Path, home: Path
) -> None:
    root, store, machine = _attachable(tmp_path)
    owner = {"enabledPlugins": {"a@m": True, "b@m": False}, "skillOverrides": {"tidy": "off"}}
    (root / SETTINGS).parent.mkdir(exist_ok=True)
    (root / SETTINGS).write_text(json.dumps(owner), "utf-8")
    _load(store, {"plugins": {"a@m": "off", "b@m": "off"}, "skills": {"tidy": "off"}})
    attached = attach(root, store=store, machine=machine, runner=Recorder())
    assert _loading(root, home) == owner and attached.load_off == ()
    # Only the entry that says otherwise is worth a word.
    assert [note for note in attached.notes if "a@m" in note and "b@m" not in note]
    detach(root, runner=Recorder())
    assert _loading(root, home) == owner


def test_an_entry_the_owner_changed_since_is_theirs(tmp_path: Path, home: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, {"plugins": {"a@m": "off"}})
    attach(root, store=store, machine=machine, runner=Recorder())
    changed = json.dumps({"enabledPlugins": {"a@m": True}})
    (root / SETTINGS).write_text(changed, "utf-8")
    detach(root, runner=Recorder())
    assert _loading(root, home) == {"enabledPlugins": {"a@m": True}}
    # Once theirs it stays theirs, back at drybag's own value too.
    (root / SETTINGS).unlink()
    attach(root, store=store, machine=machine, runner=Recorder())
    for value in (True, False):
        (root / SETTINGS).write_text(json.dumps({"enabledPlugins": {"a@m": value}}), "utf-8")
        attach(root, store=store, machine=machine, runner=Recorder())
        assert read_load_ledger(root) == ()
    detach(root, runner=Recorder())
    assert _loading(root, home) == {"enabledPlugins": {"a@m": False}}


def test_an_entry_is_recorded_before_the_settings_file_holds_it(
    tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, {"skills": {"tidy": "off"}})
    real = fsops.write_within

    def full(base: Path, relative: str, text: str) -> None:
        if relative == SETTINGS:
            raise OSError(28, "No space left on device")
        real(base, relative, text)

    monkeypatch.setattr(fsops, "write_within", full)
    with pytest.raises(OSError):
        attach(root, store=store, machine=machine, runner=Recorder())
    assert read_load_ledger(root) == (("skillOverrides", "tidy"),)


@pytest.mark.parametrize("fault", ["plate", "misspelt", "user-settings"])
def test_a_file_that_cannot_be_read_changes_nothing(tmp_path: Path, home: Path, fault: str) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, EVERYTHING)
    attach(root, store=store, machine=machine, runner=Recorder())
    if fault == "plate":
        _load(store, "<<<<<<< ours")
    elif fault == "misspelt":
        _load(store, {"plugins": {"*": "Off"}})
    else:
        (home / ".claude" / "settings.json").write_text("{", "utf-8")
    attached = attach(root, store=store, machine=machine, runner=Recorder())
    assert _loading(root, home) == _whole(home)
    assert any("so nothing changes in" in note for note in attached.notes)
    detach(root, runner=Recorder())
    assert _loading(root, home) == {}


def test_a_ledger_this_drybag_cannot_read_is_kept(tmp_path: Path, home: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, EVERYTHING)
    path = common_directory(root) / LOAD_LEDGER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"format": 2}', "utf-8")
    attached = attach(root, store=store, machine=machine, runner=Recorder())
    assert BAD_LEDGER in attached.notes and _loading(root, home) == {}
    assert BAD_LEDGER in detach(root, runner=Recorder()).notes
    assert path.read_text("utf-8") == '{"format": 2}'


def test_detach_after_an_older_drybags_takes_the_switches_back(tmp_path: Path, home: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _load(store, EVERYTHING)
    attach(root, store=store, machine=machine, runner=Recorder())
    (common_directory(root) / "drybag/attach.json").unlink()
    with pytest.raises(Failure, match="is not there, as an older drybag's"):
        detach(root, runner=Recorder())
    assert _loading(root, home) == {}
