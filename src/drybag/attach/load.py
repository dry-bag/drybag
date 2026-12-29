"""What the overlay keeps Claude Code from loading in the bound checkout: plugins, skills and the
user's global rules, folded over the plates' `claude/load.json`.

The file is an object of up to three keys. `plugins` maps a plugin id (`name@marketplace`) and
`skills` a skill name to `"off"` or `"on"`, with `"*"` for every one no plate switches on; `rules`
is itself `"off"` or `"on"`. The last plate's word wins, name by name.

`settings` turns the fold into the keys Claude Code reads. Neither `enabledPlugins` nor
`skillOverrides` takes a wildcard (measured on 2.1.358), so `"*"` is written out name by name, from
the machine owner's `~/.claude/settings.json` and `~/.claude/skills/`; a plugin or skill added there
later is a difference `doctor` names and the next `attach` writes. drybag's own plugin is no part of
`"*"`, since the overlay's rules and hooks reach a session through it.

This saves context and guards nothing, so every fault is a note, and nothing changes until it is
mended.

An entry is a settings key and, in an object or a list, the name it holds there. The ledger records
the entries `attach` added, and only those are taken back, each only while it holds drybag's value.
"""

from __future__ import annotations

import json
import os
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from drybag import fsops
from drybag.attach.connectors import fold_connectors, gaps
from drybag.attach.items import PROJECT_CLAUDE
from drybag.attach.permissions import LOCAL_SETTINGS
from drybag.binding import LOAD_LEDGER_FILE, LOAD_LEDGER_NAME, common_directory
from drybag.config.plates import Plate
from drybag.jsonobject import json_object
from drybag.printed import quoted

LOAD_FILE = "load.json"
OFF, ON, REST = "off", "on", "*"
PLUGINS, SKILLS, RULES = "plugins", "skills", "rules"

ENABLED_PLUGINS = "enabledPlugins"
SKILL_OVERRIDES = "skillOverrides"
EXCLUDES = "claudeMdExcludes"
# Not a key but the list inside one, which holds a rule for each connector id switched off.
DENIALS = "permissions.deny"
SYNCED_PLUGINS = "syncClaudeAiPlugins"
SYNCED_SKILLS = "syncClaudeAiSkills"
BUNDLED_SKILLS = "disableBundledSkills"
# The value each entry is written with: under its name in an object, or as the key's own.
NAMED: dict[str, object] = {ENABLED_PLUGINS: False, SKILL_OVERRIDES: OFF}
WHOLE: dict[str, object] = {SYNCED_PLUGINS: False, SYNCED_SKILLS: False, BUNDLED_SKILLS: True}

# drybag's own plugin, whichever marketplace it came from.
OWN_PLUGIN = "drybag@"
# What makes a directory a skill: `synced/` and `.trash/`, beside the user's own, hold none.
SKILL_FILE = "SKILL.md"

Entry = tuple[str, str]

UNUSABLE = (
    "{path} cannot be read as a JSON object, so nothing changes in which plugins, skills and "
    "global rules load until it can"
)
BAD_VALUE = (
    '{path}: {name} is not "off" or "on", or is no key this file takes, so nothing changes in '
    "which plugins, skills and global rules load until it is"
)
UNLISTED = (
    "the plugins or the skills under {path} cannot be read, so nothing changes in which plugins, "
    "skills and global rules load until they can"
)
BAD_LEDGER = (
    f"{LOAD_LEDGER_NAME} is not a ledger this drybag can read, so nothing changes in which "
    "plugins, skills and global rules load: repair it, or remove it once you have taken back by "
    "hand what it names"
)
OWNERS = f"{LOCAL_SETTINGS}: {{entries}} was not written by drybag and stays as it is"


@dataclass(frozen=True)
class LoadFold:
    """The last word of the plates by `(section, name)`, `rules` under its own name twice."""

    states: dict[tuple[str, str], bool]
    notes: tuple[str, ...] = ()
    usable: bool = True


def fold_load(plates: Sequence[Plate]) -> LoadFold:
    states: dict[tuple[str, str], bool] = {}
    notes: list[str] = []
    usable = True
    for plate in plates:
        path = plate.directory / PROJECT_CLAUDE / LOAD_FILE
        shown = quoted(str(path))
        try:
            document = json_object(fsops.read_regular_text(path), shown, error=ValueError)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            notes.append(UNUSABLE.format(path=shown))
            usable = False
            continue
        for section, value in document.items():
            named = value if section in (PLUGINS, SKILLS) else {section: value}
            if section not in (PLUGINS, SKILLS, RULES) or not isinstance(named, dict):
                notes.append(BAD_VALUE.format(path=shown, name=quoted(section)))
                usable = False
                continue
            for name, state in named.items():
                if state in (OFF, ON):
                    states[section, name] = state == ON
                else:
                    notes.append(BAD_VALUE.format(path=shown, name=quoted(name)))
                    usable = False
    return LoadFold(states, tuple(notes), usable)


def _user_plugins(claude: Path) -> list[str]:
    """The plugins the user's own settings switch on, drybag's left out."""
    try:
        text = fsops.read_regular_text(claude / "settings.json")
    except FileNotFoundError:
        return []
    plugins = json_object(text, "settings.json", error=ValueError).get(ENABLED_PLUGINS, {})
    if not isinstance(plugins, dict):
        raise ValueError(ENABLED_PLUGINS)
    return [id for id, on in plugins.items() if on and not id.startswith(OWN_PLUGIN)]


def _user_skills(claude: Path) -> list[str]:
    skills = claude / SKILLS
    try:
        names = os.listdir(skills)
    except FileNotFoundError:
        return []
    return [name for name in names if fsops.is_file(skills / name / SKILL_FILE)]


def settings(fold: LoadFold, home: Path) -> tuple[Entry, ...]:
    """The entries the fold asks for, sorted. Raises `OSError` or `ValueError` where `"*"` has to
    be written out and what `home` holds cannot be read."""
    claude = home / ".claude"
    found: set[Entry] = set()
    for section, key, whole, listed in (
        (PLUGINS, ENABLED_PLUGINS, (SYNCED_PLUGINS,), _user_plugins),
        (SKILLS, SKILL_OVERRIDES, (SYNCED_SKILLS, BUNDLED_SKILLS), _user_skills),
    ):
        states = {name: on for (at, name), on in fold.states.items() if at == section}
        if not states.pop(REST, True):
            found.update((each, "") for each in whole)
            found.update((key, name) for name in listed(claude) if name not in states)
        found.update((key, name) for name, on in states.items() if not on)
    if not fold.states.get((RULES, RULES), True):
        found |= {(EXCLUDES, str(claude / "CLAUDE.md")), (EXCLUDES, str(claude / "rules" / "**"))}
    return tuple(sorted(found))


@dataclass(frozen=True)
class LoadChange:
    """The entries one run adds and takes back, and those the ledger records after it."""

    add: tuple[Entry, ...] = ()
    withdraw: tuple[Entry, ...] = ()
    record: tuple[Entry, ...] = ()
    notes: tuple[str, ...] = ()
    # A file could not be read, so what the overlay asks for is not known and nothing changes.
    stuck: bool = False


def _denied(raw: dict[str, Any]) -> list[Any] | None:
    """The `permissions.deny` list of the document, `None` where something else is there."""
    permissions = raw.get("permissions", {})
    denied = permissions.get("deny", []) if isinstance(permissions, dict) else None
    return denied if isinstance(denied, list) else None


def _present(raw: dict[str, Any], entry: Entry) -> bool:
    """Whether the document says anything at `entry`; a container of another shape does."""
    key, name = entry
    if key == DENIALS:
        return (denied := _denied(raw)) is None or name in denied
    if key not in raw or key in WHOLE:
        return key in raw
    return not isinstance(raw[key], list if key == EXCLUDES else dict) or name in raw[key]


def _ours(raw: dict[str, Any], entry: Entry) -> bool:
    """Whether the document holds `entry` with the value drybag writes."""
    key, name = entry
    if key == DENIALS:
        return name in (_denied(raw) or [])
    if key in WHOLE:
        return raw.get(key) is WHOLE[key]
    held = raw.get(key)
    if key == EXCLUDES:
        return isinstance(held, list) and name in held
    return isinstance(held, dict) and name in held and held[name] == NAMED[key]


def change(raw: dict[str, Any], wanted: Collection[Entry], held: Collection[Entry]) -> LoadChange:
    """What `raw` needs for `wanted`, with `held` the entries an earlier run added. Anything
    already there that `held` does not name is the owner's: left, unrecorded, and noted where it
    says otherwise."""
    add = tuple(entry for entry in wanted if not _present(raw, entry))
    withdraw = tuple(entry for entry in held if entry not in wanted and _ours(raw, entry))
    record = tuple(e for e in wanted if e in add or (e in held and _ours(raw, e)))
    against = [entry for entry in wanted if _present(raw, entry) and not _ours(raw, entry)]
    notes = (OWNERS.format(entries=said(against)),) if against else ()
    return LoadChange(add, withdraw, record, notes)


def apply(raw: dict[str, Any], made: LoadChange) -> None:
    """`raw` with `made` done; an object or a list the take-back emptied goes with it."""
    for key, name in made.withdraw:
        if key == DENIALS:
            permissions = raw["permissions"]
            permissions["deny"].remove(name)
            if not permissions["deny"]:
                del permissions["deny"]
            if not permissions:
                del raw["permissions"]
            continue
        if key in WHOLE:
            del raw[key]
            continue
        if key == EXCLUDES:
            raw[key].remove(name)
        else:
            del raw[key][name]
        if not raw[key]:
            del raw[key]
    for key, name in made.add:
        if key in WHOLE:
            raw[key] = WHOLE[key]
        elif key == DENIALS:
            raw.setdefault("permissions", {}).setdefault("deny", []).append(name)
        elif key == EXCLUDES:
            raw.setdefault(key, []).append(name)
        else:
            raw.setdefault(key, {})[name] = NAMED[key]


def said(entries: Collection[Entry]) -> str:
    """The entries as a line says them: each key with its names."""
    keys: dict[str, list[str]] = {}
    for key, name in entries:
        keys.setdefault(key, []).extend([quoted(name)] if name else [])
    return "; ".join(f"{key} ({', '.join(names)})" if names else key for key, names in keys.items())


def as_json(entries: Collection[Entry]) -> list[str]:
    return [f"{key}: {name}" if name else key for key, name in entries]


def read_load_ledger(root: Path) -> tuple[Entry, ...] | None:
    """The entries `attach` added, none where there is no ledger, `None` where it is unreadable."""
    try:
        text = fsops.read_regular_text(common_directory(root) / LOAD_LEDGER_FILE)
        raw = json_object(text, LOAD_LEDGER_NAME, error=ValueError)
    except FileNotFoundError:
        return ()
    except (OSError, ValueError):
        return None
    entries = raw.get("entries")
    known = {*NAMED, *WHOLE, EXCLUDES, DENIALS}
    if raw.get("format") != 1 or not isinstance(entries, list):
        return None
    if not all(
        isinstance(each, list)
        and len(each) == 2
        and all(isinstance(part, str) for part in each)
        and each[0] in known
        for each in entries
    ):
        return None
    return tuple((key, name) for key, name in entries)


def write_load_ledger(root: Path, entries: Collection[Entry]) -> None:
    """Record `entries`, or remove the ledger where there is none to record."""
    common = common_directory(root)
    if not entries:
        fsops.remove_within(common, LOAD_LEDGER_FILE)
        return
    document = {"format": 1, "entries": [list(entry) for entry in entries]}
    fsops.write_within(common, LOAD_LEDGER_FILE, json.dumps(document, indent=2) + "\n")


def planned_load(
    raw: dict[str, Any],
    plates: Sequence[Plate],
    held: tuple[Entry, ...] | None,
    home: Path | None,
) -> LoadChange:
    """The one reading of the overlay, the user's Claude Code directory and the ledger, so
    `attach`, `attach --check` and `doctor` cannot disagree. A fault in any changes nothing."""
    fold = fold_load(plates)
    if held is None:
        return LoadChange(notes=(*fold.notes, BAD_LEDGER), stuck=True)
    if not fold.usable or home is None:
        return LoadChange(record=held, notes=fold.notes, stuck=True)
    try:
        wanted = settings(fold, home)
    except (OSError, ValueError):
        unread = UNLISTED.format(path=quoted(str(home / ".claude")))
        return LoadChange(record=held, notes=(*fold.notes, unread), stuck=True)
    # The connectors' files are read by `attach.mcp` too, which says a fault in them: the rules
    # for their ids then stay as they are.
    connectors = fold_connectors(plates)
    if connectors.usable:
        rules = {(DENIALS, f"mcp__{id}") for id in connectors.denied_ids}
    else:
        rules = {entry for entry in held if entry[0] == DENIALS}
    made = change(raw, tuple(sorted({*wanted, *rules})), held)
    notes = (*fold.notes, *made.notes, *gaps(connectors, home).notes)
    return LoadChange(made.add, made.withdraw, made.record, notes)
