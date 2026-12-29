"""The claude.ai connectors a project keeps, folded over the `connectors` of the plates'
`claude/mcp.json`.

A name maps to an object, which says what the connector is and never whether it is on, or to `"off"`
or `"on"`; `"*"` is every one the plates name and no plate switches. So one plate lists the
connectors once and a project says `"*": "off"` with the few it wants. The last plate wins the
object and the state apart. The object holds `names`, as Claude Code's command line shows them
(`claude.ai <name>` where it gives none), and `ids`, as the desktop app's tools carry them
(`mcp__<id>__…`): the app delivers connectors itself, under an id of the signed-in account, and
passes no `deniedMcpServers` entry; there only a `permissions.deny` rule for `mcp__<id>` reaches one
(measured on Claude Code 2.1.358). So a connector switched off is a denied server name for each of
its names (`attach.mcp`) and a denied tool rule for each of its ids (`attach.load`).

Neither side takes a wildcard, so a connector no plate names stays on. Claude Code records in
`~/.claude.json` which connectors its command line has ever reached, over every account; against
that list `gaps` says what the plates leave out and what they want and it never saw. It is no
documented file, so one that is absent or shaped otherwise says nothing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from drybag import fsops
from drybag.attach.items import PROJECT_CLAUDE
from drybag.config.plates import Plate
from drybag.jsonobject import json_object
from drybag.printed import quoted

CONNECTORS_KEY = "connectors"
MCP_FILE = "mcp.json"
OFF, ON, REST = "off", "on", "*"
# What the command line puts before a connector's name.
SHOWN = "claude.ai "
SEEN_KEY = "claudeAiMcpEverConnected"
_ID = re.compile(r"[A-Za-z0-9_-]+")

BAD_CONNECTOR = (
    '{path}: the connectors entry {name} is not "off", "on" or an object of "names" and "ids" that '
    "are lists of strings, so no connector and no MCP server changes until it is"
)
NO_ID = (
    "connector(s) with no id in the overlay stay on in the desktop app, and are off in the command "
    "line alone: {names}"
)
UNLISTED = (
    "connector(s) the command line has reached on this machine and no plate names, so nothing "
    "switches them off here: {names}"
)
UNSEEN = (
    "connector(s) wanted here that the command line has never reached on this machine, so an "
    "account may lack them: {names}; connecting one is yours to do, on claude.ai"
)


@dataclass(frozen=True)
class Connector:
    names: tuple[str, ...]
    ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConnectorFold:
    """`off` with the plate that says so, `on` for each name a plate switches on; `rest_off` where
    every other one goes."""

    known: dict[str, Connector]
    off: dict[str, Plate]
    on: tuple[str, ...] = ()
    rest_off: bool = False
    notes: tuple[str, ...] = ()
    usable: bool = True

    @property
    def denied_names(self) -> dict[str, Plate]:
        return {shown: at for name, at in self.off.items() for shown in self._of(name).names}

    @property
    def denied_ids(self) -> tuple[str, ...]:
        return tuple(id for name in self.off for id in self._of(name).ids)

    def _of(self, name: str) -> Connector:
        return self.known.get(name) or Connector((SHOWN + name,))


def _connector(name: str, value: object) -> Connector | None:
    if not isinstance(value, dict) or value.keys() - {"names", "ids"}:
        return None
    names, ids = value.get("names", [SHOWN + name]), value.get("ids", [])
    if not all(isinstance(held, list) for held in (names, ids)):
        return None
    if not all(isinstance(each, str) and each.strip() == each and each for each in (*names, *ids)):
        return None
    return Connector(tuple(names), tuple(ids)) if all(map(_ID.fullmatch, ids)) else None


def fold_connectors(plates: Sequence[Plate]) -> ConnectorFold:
    known: dict[str, Connector] = {}
    states: dict[str, tuple[bool, Plate]] = {}
    notes: list[str] = []
    usable = True
    for plate in plates:
        path = plate.directory / PROJECT_CLAUDE / MCP_FILE
        try:
            document = json_object(fsops.read_regular_text(path), str(path), error=ValueError)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            # `fold_mcp` reads the same file and says it.
            usable = False
            continue
        entries = document.get(CONNECTORS_KEY, {})
        for name, value in (entries if isinstance(entries, dict) else {"": entries}).items():
            connector = _connector(name, value)
            if name and value in (OFF, ON):
                states[name] = (value == ON, plate)
            elif connector is not None and name not in ("", REST):
                known[name] = connector
            else:
                usable = False
                notes.append(BAD_CONNECTOR.format(path=quoted(str(path)), name=quoted(name)))
    if not usable:
        return ConnectorFold(known, {}, notes=tuple(notes), usable=False)
    rest_on, rest_plate = states.pop(REST, (True, None))
    off = {name: plate for name, (on, plate) in states.items() if not on}
    if rest_plate is not None and not rest_on:
        off |= {name: rest_plate for name in known if name not in states}
    wanted = tuple(sorted(name for name, (on, _) in states.items() if on))
    fold = ConnectorFold(known, dict(sorted(off.items())), wanted, not rest_on)
    if bare := [name for name in fold.off if not fold._of(name).ids]:
        notes.append(NO_ID.format(names=_listed(bare)))
    return ConnectorFold(known, fold.off, wanted, not rest_on, tuple(notes))


def _listed(names: Sequence[str]) -> str:
    return ", ".join(quoted(name) for name in names)


@dataclass(frozen=True)
class Gaps:
    unlisted: tuple[str, ...] = ()
    unseen: tuple[str, ...] = ()

    @property
    def notes(self) -> tuple[str, ...]:
        said = ((UNLISTED, self.unlisted), (UNSEEN, self.unseen))
        return tuple(line.format(names=_listed(names)) for line, names in said if names)


def gaps(fold: ConnectorFold, home: Path) -> Gaps:
    """Where every other connector goes, what the command line has reached that no plate names;
    and what the plates switch on that it has never reached."""
    if not (fold.rest_off or fold.on):
        return Gaps()
    try:
        document = json_object(
            fsops.read_regular_text(home / ".claude.json"), ".claude.json", error=ValueError
        )
    except (OSError, ValueError):
        return Gaps()
    seen = document.get(SEEN_KEY)
    if not isinstance(seen, list) or not all(isinstance(name, str) for name in seen):
        return Gaps()
    named = {name for each in {*fold.known, *fold.off, *fold.on} for name in fold._of(each).names}
    unlisted = tuple(sorted(set(seen) - named)) if fold.rest_off else ()
    unseen = tuple(name for name in fold.on if not set(fold._of(name).names) & set(seen))
    return Gaps(unlisted, unseen)


CONNECTORS_OFF = (
    "drybag: claude.ai connectors switched off for this project: {names}. To turn one on, set it "
    '"on" under "connectors" in {path}, run `drybag attach` and start a new session. If the tools '
    "of one are here all the same, the overlay lacks its current id: say so"
)


def off_line(plates: Sequence[Plate]) -> str | None:
    """The one line a session hears of the connectors that are off here."""
    fold = fold_connectors(plates)
    if not fold.off:
        return None
    path = plates[-1].directory / PROJECT_CLAUDE / MCP_FILE
    return CONNECTORS_OFF.format(names=_listed(tuple(fold.off)), path=quoted(str(path)))
