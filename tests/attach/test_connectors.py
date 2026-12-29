"""The claude.ai connectors a project keeps: the fold of the plates, the entries `attach` writes
for the command line and the desktop app, and what is said of them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from drybag.attach import hooks
from drybag.attach.check import check
from drybag.attach.connectors import fold_connectors, gaps
from drybag.attach.mcp import fold_mcp
from drybag.attach.write import attach, detach
from drybag.config.plates import Plate, PlateKind
from drybag.hooks.api import HookEvent
from tests.attach.test_rules import _checkout, _overlay
from tests.attach.test_write import SETTINGS, _attachable
from tests.gitfixture import needs_git
from tests.runners import Recorder, claude_code
from tests.sessions import NO_CONFIG

KNOWN = {
    "Alpha": {"names": ["claude.ai Alpha", "claude.ai Alpha (2)"], "ids": ["id-a1", "id-a2"]},
    "Beta": {"ids": ["id-b"]},
    "Gamma": {},
}
# One project that keeps Beta alone, of the connectors the common plate knows.
ONLY_BETA = {"*": "off", "Beta": "on"}
RULES = ["mcp__id-a1", "mcp__id-a2"]
DENIED = ["claude.ai Alpha", "claude.ai Alpha (2)", "claude.ai Gamma"]


def _plates(tmp_path: Path, *bodies: object) -> list[Plate]:
    held = []
    for at, body in enumerate(bodies):
        directory = tmp_path / f"plate{at}"
        (directory / "claude").mkdir(parents=True)
        (directory / "claude" / "mcp.json").write_text(json.dumps(body), encoding="utf-8")
        held.append(Plate(PlateKind.TAG, directory.name, directory))
    return held


def _connectors(store: Path, body: object, plate: str = "common") -> None:
    path = store.parents[2] / plate / "claude" / "mcp.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"connectors": body}), encoding="utf-8")


def _settings(root: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    return loaded


def _denied(root: Path) -> tuple[list[str], list[str]]:
    held = _settings(root)
    names = [entry["serverName"] for entry in held.get("deniedMcpServers", [])]
    return sorted(names), held.get("permissions", {}).get("deny", [])


def test_a_project_keeps_only_the_connectors_it_switches_on(tmp_path: Path) -> None:
    fold = fold_connectors(_plates(tmp_path, {"connectors": KNOWN}, {"connectors": ONLY_BETA}))
    assert sorted(fold.denied_names) == DENIED
    assert sorted(fold.denied_ids) == ["id-a1", "id-a2"]
    assert fold.on == ("Beta",)
    assert len(fold.notes) == 1 and "Gamma" in fold.notes[0] and "Alpha" not in fold.notes[0]


def test_knowing_a_connector_switches_nothing(tmp_path: Path) -> None:
    fold = fold_connectors(_plates(tmp_path, {"connectors": KNOWN}))
    assert (fold.off, fold.on, fold.notes) == ({}, (), ())


def test_a_later_plates_object_changes_the_ids_and_not_the_state(tmp_path: Path) -> None:
    newer = {"connectors": {"Beta": {"ids": ["id-new"]}}}
    fold = fold_connectors(
        _plates(tmp_path, {"connectors": {**KNOWN}}, {"connectors": {"Beta": "off"}}, newer)
    )
    assert fold.denied_ids == ("id-new",)


@pytest.mark.parametrize(
    "body",
    [
        "off",
        ["Alpha"],
        {"Alpha": "Off"},
        {"Alpha": {"id": "id-a1"}},
        {"Alpha": {"ids": "id-a1"}},
        {"Alpha": {"ids": ["id a1"]}},
        {"*": {"ids": ["id-a1"]}},
    ],
)
def test_a_value_the_key_does_not_take_is_said_and_changes_nothing(
    tmp_path: Path, body: object
) -> None:
    plates = _plates(tmp_path, {"connectors": {**KNOWN, "Beta": "off"}}, {"connectors": body})
    fold = fold_connectors(plates)
    assert not fold.usable and fold.off == {} and len(fold.notes) == 1
    assert not fold_mcp(plates).usable


def test_a_connector_switched_on_under_a_cut_allowlist_is_said(tmp_path: Path) -> None:
    body = {"mcpServers": {"*": "off"}, "connectors": {"Beta": "on"}}
    fold = fold_mcp(_plates(tmp_path, body))
    assert fold.usable and any("allowlist takes no connector" in note for note in fold.notes)


def test_attach_denies_names_and_ids_and_detach_leaves_what_was_there(tmp_path: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _connectors(store, KNOWN)
    _connectors(store, ONLY_BETA, "projects/p")
    own = {"permissions": {"deny": ["Bash(rm:*)", RULES[0]]}, "model": "opus"}
    (root / SETTINGS).parent.mkdir(exist_ok=True)
    (root / SETTINGS).write_text(json.dumps(own), encoding="utf-8")
    runner = Recorder(on_call=claude_code(root))
    assert RULES[1] in check(root, store=store, machine=machine).summary
    attach(root, store=store, machine=machine, runner=runner)
    assert _denied(root) == (DENIED, ["Bash(rm:*)", *RULES])
    # Beta goes and Alpha comes back; the rule the owner wrote for Alpha stays.
    _connectors(store, {"*": "off", "Alpha": "on"}, "projects/p")
    attach(root, store=store, machine=machine, runner=runner)
    names, rules = _denied(root)
    assert names == ["claude.ai Beta", "claude.ai Gamma"]
    assert rules == ["Bash(rm:*)", RULES[0], "mcp__id-b"]
    detach(root, runner=runner)
    left = _settings(root)
    assert {key: left[key] for key in own} == own and "deniedMcpServers" not in left


def test_a_file_that_cannot_be_read_keeps_the_rules_that_stand(tmp_path: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _connectors(store, {**KNOWN, "Alpha": "off"})
    _connectors(store, {"Alpha": KNOWN["Alpha"]}, "projects/p")
    runner = Recorder(on_call=claude_code(root))
    attach(root, store=store, machine=machine, runner=runner)
    held = _denied(root)
    assert held[1] == RULES
    _connectors(store, {"Alpha": "Off"}, "projects/p")
    attach(root, store=store, machine=machine, runner=runner)
    assert _denied(root) == held


def test_a_deny_list_of_another_shape_is_left(tmp_path: Path) -> None:
    root, store, machine = _attachable(tmp_path)
    _connectors(store, KNOWN)
    _connectors(store, ONLY_BETA, "projects/p")
    (root / SETTINGS).parent.mkdir(exist_ok=True)
    (root / SETTINGS).write_text('{"permissions": {"deny": "Bash"}}', encoding="utf-8")
    done = attach(root, store=store, machine=machine, runner=Recorder())
    assert _settings(root)["permissions"]["deny"] == "Bash"
    assert any("was not written by drybag" in note for note in done.notes)


def test_gaps_name_what_no_plate_lists_and_what_was_never_reached(tmp_path: Path) -> None:
    fold = fold_connectors(_plates(tmp_path, {"connectors": KNOWN}, {"connectors": ONLY_BETA}))
    assert gaps(fold, tmp_path).notes == ()
    seen = {"claudeAiMcpEverConnected": ["claude.ai Alpha (2)", "claude.ai Delta"]}
    (tmp_path / ".claude.json").write_text(json.dumps(seen), encoding="utf-8")
    found = gaps(fold, tmp_path)
    assert (found.unlisted, found.unseen) == (("claude.ai Delta",), ("Beta",))
    # With nothing switched, the machine's own list is nobody's business.
    assert gaps(fold_connectors([]), tmp_path).notes == ()


@needs_git
def test_a_session_hears_one_line_of_what_is_off(tmp_path: Path) -> None:
    overlay = _overlay(tmp_path)
    root = _checkout(tmp_path)
    handler = next(h for h in hooks.register() if h.name == "overlay-connectors-off")
    event = HookEvent("SessionStart", "s", None, None, {}, root, root, {})
    common, project = (overlay / at / "claude" / "mcp.json" for at in ("common", "projects/p"))
    common.write_text(json.dumps({"connectors": KNOWN}), encoding="utf-8")
    assert handler.run(event, NO_CONFIG).context is None
    project.write_text(json.dumps({"connectors": ONLY_BETA}), encoding="utf-8")
    line = handler.run(event, NO_CONFIG).context
    assert line is not None and "\n" not in line
    assert "Alpha" in line and "Gamma" in line and "Beta" not in line and "id-a1" not in line
    assert str(project) in line
