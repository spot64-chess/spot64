#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Render the roadmap documents from one plan file.

The plan is a YAML file kept outside version control. This script reads it once and writes
two tiers of output:

* the full plan, as Markdown and one HTML file, next to the plan file;
* the published roadmap, ``docs/ROADMAP.md`` and ``docs/roadmap.html``.

The published tier is built from ``public_view``, which copies only the fields named in the
``PUBLIC_*`` tuples below. A field that is not in a tuple cannot reach a published file, so
adding a private field to the plan needs no change here. Everything the full tier shows
beyond the published fields is described by the plan's own ``local`` section.

Before any file is written the plan is validated (every field the renderer reads, checked
against ``PLAN_SHAPE`` and, when the full plan is written, ``LOCAL_SHAPE``; pillar and module
IDs; architecture links; each size's length and description; the shape of dependency,
earlier-ID and set-aside entries; dependency targets; an acyclic graph; each earlier ID
mapped once) and the published text is searched for every term in the ``--deny`` files.
A failed check writes nothing and exits with status 1.

Run from the repository root::

    uv run scripts/roadmap/render.py
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = REPO / ".docs" / "roadmap" / "plan.yaml"
ID_RE = re.compile(r"^(P[1-9])\.(M[1-9])\.F\d\d$")

# --- the published allowlist -------------------------------------------------------------
PUBLIC_META = ("title", "version", "date", "baseline")
PUBLIC_TOP = (
    "vision",
    "principles",
    "architecture",
    "workflow",
    "waves_intro",
    "waves",
    "pickup",
    "outside_intro",
    "outside_plan",
    "earlier_intro",
    "set_aside",
    "changes",
)
PUBLIC_GROUP = ("id", "title", "summary")
PUBLIC_WAVE = ("number", "theme", "outcome")
PUBLIC_FEATURE = (
    "id",
    "title",
    "outcome",
    "scope_in",
    "scope_out",
    "size",
    "depends_on",
    "risk",
    "unknowns",
    "platforms",
    "platform_notes",
    "acceptance",
    "status",
    "issues",
    "blocked_on",
    "earlier_ids",
    "done",
)
PUBLIC_DETAILS = (
    ("scope_in", "In scope"),
    ("scope_out", "Out of scope"),
    ("acceptance", "Acceptance criteria"),
    ("risk", "Risk"),
    ("unknowns", "Key unknowns"),
    ("platforms", "Platforms"),
    ("platform_notes", "Platform notes"),
)
STATUS_LABEL = {"new": "New", "planned": "Planned", "partial": "Partly built"}
SHOWN_STATUS = {**STATUS_LABEL, "done": "Done"}
KIND_LABEL = {"hard": "required", "soft": "helpful"}
LATER = "Later"
DONE = "Done"

Plan = dict[str, Any]
Feature = dict[str, Any]


class PlanError(Exception):
    """The plan file is inconsistent."""


# --- the plan's shape ----------------------------------------------------------------------
# A shape is one of: TEXT (non-blank text), WORDS (text, which may be blank), NUMBER (a
# positive number), WHOLE (a positive whole number), VALUE (non-blank text, a number or a
# date), a ``Many`` list, or a mapping of field names to shapes. A field name ending in "?"
# may be left out or left empty (``null``); otherwise it must match. Fields not named here
# are not checked. A field is WORDS only where the page shows a blank value as nothing, such
# as a principle with only a title.
TEXT = "text"
WORDS = "words"
NUMBER = "number"
WHOLE = "whole"
VALUE = "value"


@dataclass(frozen=True)
class Many:
    """A list whose every entry has the shape ``item``; ``empty_ok`` allows no entries."""

    item: Shape
    empty_ok: bool = False


type Shape = str | Many | dict[str, Shape]

TITLED: dict[str, Shape] = {"title": TEXT, "text": WORDS}
GROUP: dict[str, Shape] = {"id": TEXT, "title": TEXT, "summary": TEXT}
WAVES = Many({"number": VALUE, "theme": TEXT, "outcome": TEXT}, empty_ok=True)
# The published waves come from the schedule, so capacity is read on every run that has it.
CAPACITY: Shape = {
    "people": Many({"id": TEXT, "name": TEXT, "hours_per_week": NUMBER}, empty_ok=True),
    "weeks_per_year": NUMBER,
    "wave_months": NUMBER,
    "hours_per_person_week": NUMBER,
    "horizon_waves": WHOLE,
    "type_order?": Many(TEXT, empty_ok=True),
    "velocity_factor?": NUMBER,
}
PLAN_SHAPE: Shape = {
    "meta": {"title": TEXT, "version": VALUE, "date": VALUE, "baseline": TEXT},
    "vision": TEXT,
    "principles": Many(TITLED),
    "architecture": {
        "intro": WORDS,
        "legend": WORDS,
        "groups": Many(
            {
                "id": TEXT,
                "title": TEXT,
                "nodes": Many({"id": TEXT, "label": TEXT, "items?": Many(TEXT, True)}),
            }
        ),
        "edges": Many({"from": TEXT, "to": TEXT}, empty_ok=True),
    },
    "workflow": {
        "intro": WORDS,
        "stages": Many(
            {
                "id": TEXT,
                "label": TEXT,
                "planned?": Many({"label": TEXT, "items": Many(TEXT, True)}, True),
            }
        ),
    },
    "waves_intro": TEXT,
    "waves?": WAVES,
    "pickup": Many(TITLED),
    "outside_intro": TEXT,
    "outside_plan": Many(TEXT),
    "earlier_intro": TEXT,
    "changes": Many({"version": VALUE, "date": VALUE, "change": TEXT}),
    "pillars": Many(
        {**GROUP, "modules": Many({**GROUP, "features": Many({}, True)}, True)}, empty_ok=True
    ),
    "local?": {"capacity?": CAPACITY},
}
SECTION: Shape = {"title": TEXT, "body": WORDS}
COLUMN: Shape = {"key": TEXT, "label": TEXT}
LOCAL_SHAPE: Shape = {
    "meta": {"based_on_sha": TEXT},
    "waves": WAVES,
    "local": {
        "title": TEXT,
        "markdown": TEXT,
        "html": TEXT,
        "banner": TEXT,
        "count_by": TEXT,
        "feature_fields": Many(COLUMN, empty_ok=True),
        "sections_before?": Many(SECTION, empty_ok=True),
        "sections_after?": Many(SECTION, empty_ok=True),
        "tables?": Many(
            {
                "title": TEXT,
                "nav": TEXT,
                "intro?": WORDS,
                "outro?": WORDS,
                "columns": Many(COLUMN, empty_ok=True),
                "rows": Many({}, empty_ok=True),
            },
            empty_ok=True,
        ),
        "capacity": CAPACITY,
    },
}


def described(value: Any) -> str:
    """A short description of a value for an error line."""
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an entry with named fields"
    return "nothing" if value is None else repr(value)


def is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def check_shape(value: Any, shape: Shape, where: str, errors: list[str]) -> None:
    """Add a line to ``errors`` for each place where ``value`` does not have ``shape``."""
    place = where or "the plan"
    if isinstance(shape, Many):
        if not isinstance(value, list):
            errors.append(f"{place}: must be a list, found {described(value)}")
        elif not value and not shape.empty_ok:
            errors.append(f"{place}: must list at least one entry")
        else:
            for number, entry in enumerate(value, 1):
                check_shape(entry, shape.item, f"{where} {number}", errors)
    elif isinstance(shape, dict):
        if not isinstance(value, dict):
            errors.append(f"{place}: must be an entry with named fields, found {described(value)}")
            return
        for key, inner in shape.items():
            name = key.removesuffix("?")
            here = f"{where}, {name}" if where else name
            optional = key.endswith("?")
            if name not in value:
                if not optional:
                    errors.append(f"{here}: missing")
            elif value[name] is not None or not optional:
                check_shape(value[name], inner, here, errors)
    elif shape == TEXT:
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{place}: must be text, found {described(value)}")
    elif shape == WORDS:
        if not isinstance(value, str):
            errors.append(f"{place}: must be text, found {described(value)}")
    elif shape == NUMBER:
        if not is_number(value) or not 0 < value < math.inf:
            errors.append(f"{place}: must be a positive number, found {described(value)}")
    elif shape == WHOLE:
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            errors.append(f"{place}: must be a whole number above zero, found {described(value)}")
    elif shape == VALUE and not (
        isinstance(value, str)
        and value.strip()
        or is_number(value)
        or isinstance(value, datetime.date)
    ):
        errors.append(f"{place}: must be text, a number or a date, found {described(value)}")


def check_bars(tables: list[dict[str, Any]], errors: list[str]) -> None:
    """A column drawn as a bar needs a number in every row and one above zero."""
    for number, table in enumerate(tables, 1):
        for col in table["columns"]:
            if not col.get("bar"):
                continue
            key = col["key"]
            values = [row.get(key) for row in table["rows"]]
            for row_number, value in enumerate(values, 1):
                if not is_number(value) or not math.isfinite(value):
                    errors.append(
                        f"local, tables {number}, rows {row_number}, {key}: must be a number,"
                        f" as column {key} is drawn as a bar, found {described(value)}"
                    )
            if values and all(is_number(v) and v <= 0 for v in values):
                errors.append(
                    f"local, tables {number}, {key}: a row needs a number above zero"
                    " to draw the bar"
                )


# --- loading and validation --------------------------------------------------------------
def features_of(plan: Plan) -> list[Feature]:
    """Every feature in document order, tagged with its pillar, module and place."""
    found: list[Feature] = []
    for pillar in plan["pillars"]:
        for module in pillar["modules"]:
            for number, feature in enumerate(module["features"], 1):
                feature["_pillar"] = pillar["id"]
                feature["_module"] = module["id"]
                feature["_place"] = f"{module['id']} feature {number}"
                found.append(feature)
    return found


def name_of(feature: Feature) -> str:
    """The feature's identifier, or its place in the plan when the identifier is unusable."""
    fid = feature.get("id")
    return fid if isinstance(fid, str) and ID_RE.match(fid) else feature["_place"]


def listed(value: Any, keys: tuple[str, ...] = ()) -> list[Any] | None:
    """``value`` as a list when it has the expected shape, else ``None``.

    Without ``keys`` every entry must be non-empty text. With ``keys`` every entry must be
    a mapping that holds non-empty text under each key. A missing value is an empty list.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    for entry in value:
        if keys:
            fields = [entry.get(key) for key in keys] if isinstance(entry, dict) else [None]
        else:
            fields = [entry]
        if any(not isinstance(field, str) or not field.strip() for field in fields):
            return None
    return value


def validate(plan: Any, *, local: bool) -> list[Feature]:
    """Check the plan and return its features; ``local`` also checks the full plan's part."""
    errors: list[str] = []
    check_shape(plan, PLAN_SHAPE, "", errors)
    if local and isinstance(plan, dict):
        check_shape(plan, LOCAL_SHAPE, "", errors)
    if errors:
        raise PlanError("\n".join(dict.fromkeys(errors)))
    if local:
        check_bars(plan["local"].get("tables") or [], errors)
    arch = plan["architecture"]
    nodes = {node["id"] for group in arch["groups"] for node in group["nodes"]}
    for number, edge in enumerate(arch["edges"], 1):
        for end in ("from", "to"):
            if edge[end] not in nodes:
                errors.append(
                    f"architecture, edges {number}, {end}: no node has the id {edge[end]!r}"
                )
    for p_number, pillar in enumerate(plan["pillars"], 1):
        pid = pillar["id"]
        if not re.fullmatch(r"P[1-9]", pid):
            errors.append(f"pillars {p_number}, id: must look like P2, found {pid!r}")
        for m_number, module in enumerate(pillar["modules"], 1):
            if not re.fullmatch(rf"{re.escape(pid)}\.M[1-9]", module["id"]):
                errors.append(
                    f"pillars {p_number}, modules {m_number}, id: must look like {pid}.M3,"
                    f" found {module['id']!r}"
                )
    feats = features_of(plan)
    sizes = plan.get("sizes")
    if sizes is None:
        errors.append("sizes: missing")
    elif not isinstance(sizes, dict):
        found = "a list" if isinstance(sizes, list) else repr(sizes)
        errors.append(f"sizes: must name each size with its weeks and about, found {found}")
    elif not sizes:
        errors.append("sizes: no size is listed")
    for key, size in sizes.items() if isinstance(sizes, dict) else ():
        if not isinstance(key, str):
            errors.append(f"size {key!r}: the name must be text, such as M")
        elif not key.strip():
            errors.append(f"size {key!r}: the name is empty; use a name such as M")
        if not isinstance(size, dict):
            errors.append(f"size {key}: must be an entry with weeks and about, found {size!r}")
            continue
        weeks = size.get("weeks")
        if (
            isinstance(weeks, bool)
            or not isinstance(weeks, int | float)
            or not 0 < weeks < math.inf
        ):
            errors.append(f"size {key}: weeks must be a positive number, found {weeks!r}")
        about = size.get("about")
        if not isinstance(about, str) or not about.strip():
            errors.append(f"size {key}: about must be a description, found {about!r}")
    seen: set[str] = set()
    for feature in feats:
        fid = feature.get("id")
        match = ID_RE.match(fid) if isinstance(fid, str) else None
        if not isinstance(fid, str) or not match:
            errors.append(
                f"{feature['_place']}: identifier must look like P2.M3.F04, found {fid!r}"
            )
            continue
        if fid in seen:
            errors.append(f"{fid}: duplicate identifier")
        seen.add(fid)
        if feature["_pillar"] != match[1] or feature["_module"] != f"{match[1]}.{match[2]}":
            errors.append(f"{fid}: listed under {feature['_module']}")
        size = feature.get("size")
        if size is not None and not isinstance(size, str):
            errors.append(f"{fid}: size must be the name of a size, found {size!r}")
        elif isinstance(sizes, dict) and sizes and size not in sizes:
            errors.append(f"{fid}: unknown size {size!r}")
        status = feature.get("status")
        if not isinstance(status, str) or status not in STATUS_LABEL:
            errors.append(f"{fid}: unknown status {status!r}")
        for key in ("title", "outcome"):
            value = feature.get(key)
            if not value:
                errors.append(f"{fid}: missing {key}")
            elif not isinstance(value, str) or not value.strip():
                errors.append(f"{fid}: {key} must be text, found {described(value)}")
        priority = feature.get("priority")
        if priority is not None and not is_number(priority):
            errors.append(f"{fid}: priority must be a number, found {described(priority)}")
        issues = feature.get("issues")
        if issues is not None and not (
            isinstance(issues, list)
            and all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in issues)
        ):
            errors.append(f"{fid}: issues must be a list of issue numbers, found {issues!r}")
        blocked = feature.get("blocked_on")
        if blocked and not isinstance(blocked, str):
            errors.append(f"{fid}: blocked_on must be text, found {described(blocked)}")
    for feature in feats:
        fid = name_of(feature)
        deps = listed(feature.get("depends_on"), ("id",))
        if deps is None:
            errors.append(f"{fid}: depends_on must be a list of entries with an id and a kind")
            continue
        for dep in deps:
            if dep["id"] not in seen:
                errors.append(f"{fid}: depends on unknown {dep['id']}")
            if dep["id"] == fid:
                errors.append(f"{fid}: depends on itself")
            kind = dep.get("kind")
            if not isinstance(kind, str) or kind not in KIND_LABEL:
                errors.append(f"{fid}: dependency kind must be hard or soft")
    mapped: dict[str, list[str]] = defaultdict(list)
    for feature in feats:
        fid = name_of(feature)
        olds = listed(feature.get("earlier_ids"))
        if olds is None:
            errors.append(f"{fid}: earlier_ids must be a list of IDs")
            continue
        for old in olds:
            mapped[old].append(fid)
    aside = plan.get("set_aside") or []
    if not isinstance(aside, list):
        errors.append("set_aside: must be a list of entries")
        aside = []
    for number, item in enumerate(aside, 1):
        if listed([item], ("earlier_id", "title", "reason")) is None:
            errors.append(f"set_aside entry {number}: needs an earlier_id, a title and a reason")
            continue
        mapped[item["earlier_id"]].append("set aside")
    for old, places in mapped.items():
        if len(places) > 1:
            errors.append(f"{old}: earlier ID mapped more than once ({', '.join(places)})")
    if errors:
        raise PlanError("\n".join(dict.fromkeys(errors)))
    cycle = find_cycle({f["id"]: [d["id"] for d in f.get("depends_on") or []] for f in feats})
    if cycle:
        raise PlanError("dependency cycle: " + " -> ".join(cycle))
    return feats


def find_cycle(deps: dict[str, list[str]]) -> list[str]:
    """Return one dependency cycle, or an empty list when the graph is acyclic."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for nxt in deps[node]:
            if state.get(nxt) == 1:
                return [*stack[stack.index(nxt) :], nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for start in deps:
        if start not in state:
            found = visit(start)
            if found:
                return found
    return []


# --- derived facts -----------------------------------------------------------------------
def derive(plan: Plan, feats: list[Feature]) -> dict[str, dict[str, Any]]:
    """Unlocks, layers, the critical path and the wave schedule for every feature."""
    by_id = {f["id"]: f for f in feats}
    order = [f["id"] for f in feats]
    weeks = {fid: float(plan["sizes"][by_id[fid]["size"]]["weeks"]) for fid in order}
    hard = {
        fid: [d["id"] for d in by_id[fid].get("depends_on") or [] if d["kind"] == "hard"]
        for fid in order
    }
    every = {fid: [d["id"] for d in by_id[fid].get("depends_on") or []] for fid in order}
    unlocks: dict[str, list[str]] = defaultdict(list)
    hard_out: dict[str, list[str]] = defaultdict(list)
    for fid in order:
        for dep in every[fid]:
            unlocks[dep].append(fid)
        for dep in hard[fid]:
            hard_out[dep].append(fid)

    topo = topological(order, every)
    layer: dict[str, int] = {}
    column: dict[str, int] = {}
    reach: dict[str, float] = {}
    best_pred: dict[str, str | None] = {}
    for fid in topo:
        layer[fid] = 1 + max((layer[d] for d in hard[fid]), default=0)
        column[fid] = 1 + max((column[d] for d in every[fid]), default=-1)
        # The longest chain counts only work still to do: a finished feature neither
        # sits on it nor lengthens it.
        if by_id[fid].get("done"):
            best_pred[fid], reach[fid] = None, 0.0
            continue
        open_deps = [d for d in hard[fid] if not by_id[d].get("done")]
        pred = max(open_deps, key=lambda d: (reach[d], d), default=None)
        best_pred[fid] = pred
        reach[fid] = weeks[fid] + (reach[pred] if pred else 0.0)
    # A chain runs through required dependencies, so a feature with none in either
    # direction is not on one, however long it is.
    linked = [fid for fid in order if hard[fid] or hard_out[fid]]
    end = max(linked, key=lambda fid: (reach[fid], fid), default=None)
    path: list[str] = []
    cursor: str | None = end if end and reach[end] else None
    while cursor:
        path.append(cursor)
        cursor = best_pred[cursor]
    path.reverse()

    descendants: dict[str, set[str]] = {}
    for fid in reversed(topo):
        below: set[str] = set()
        for nxt in unlocks[fid]:
            below.add(nxt)
            below |= descendants[nxt]
        descendants[fid] = below

    waves = schedule(plan, feats, weeks, hard, descendants)
    facts: dict[str, dict[str, Any]] = {}
    for fid in order:
        feature = by_id[fid]
        if feature.get("done"):
            ready = DONE
        elif feature.get("blocked_on"):
            ready = "Waiting on a decision"
        elif any(not by_id[dep].get("done") for dep in hard[fid]):
            ready = "Needs earlier items"
        else:
            ready = "Ready"
        facts[fid] = {
            "weeks": weeks[fid],
            "placed": DONE if feature.get("done") else wave_label(waves.get(fid, {}).get("wave")),
            "unlocks": unlocks[fid],
            "reach": len(descendants[fid]),
            "layer": layer[fid],
            "column": column[fid],
            "critical": fid in path,
            "standalone": not every[fid] and not unlocks[fid],
            "ready": ready,
            "wave": waves.get(fid, {}).get("wave"),
            "slot": waves.get(fid),
        }
    weeks_left = reach[end] if end else 0.0
    no_chain = (
        "Every item on a chain of required dependencies is finished."
        if linked
        else "No feature has a required dependency, so there is no chain."
    )
    # With no dependency of either kind there is nothing to draw; say so instead.
    no_graph = (
        None
        if any(every[fid] for fid in order)
        else "No feature depends on another, so there is no dependency graph."
    )
    facts["_"] = {
        "critical_path": path,
        "critical_weeks": weeks_left,
        "no_chain": no_chain,
        "no_graph": no_graph,
    }
    return facts


def topological(order: list[str], deps: dict[str, list[str]]) -> list[str]:
    done: list[str] = []
    placed: set[str] = set()
    pending = list(order)
    while pending:
        rest = []
        for fid in pending:
            if all(d in placed for d in deps[fid]):
                done.append(fid)
                placed.add(fid)
            else:
                rest.append(fid)
        pending = rest
    return done


def schedule(
    plan: Plan,
    feats: list[Feature],
    weeks: dict[str, float],
    hard: dict[str, list[str]],
    descendants: dict[str, set[str]],
) -> dict[str, dict[str, Any]]:
    """Pack features into waves against each person's capacity.

    A feature starts only after its hard dependencies finish. Each person works on one
    feature at a time. When someone becomes free they take the best-ranked feature that
    can start at once; if none can, the one that can start soonest. Ranking is the plan's
    explicit priority, then the plan's type order, then how much a feature unblocks.
    Features waiting on a decision, and features that would finish after the horizon,
    stay unscheduled. A feature belongs to the wave in which most of its work falls.
    """
    capacity = (plan.get("local") or {}).get("capacity")
    if not capacity:
        return {}
    finished = {f["id"] for f in feats if f.get("done")}
    hard = {fid: [d for d in deps if d not in finished] for fid, deps in hard.items()}
    per_wave = {
        p["id"]: p["hours_per_week"]
        * capacity["weeks_per_year"]
        * capacity["wave_months"]
        / 12
        / capacity["hours_per_person_week"]
        * (capacity.get("velocity_factor") or 1.0)
        for p in capacity["people"]
    }
    horizon = capacity["horizon_waves"]
    type_order = capacity.get("type_order") or []

    def rank(feature: Feature) -> tuple[float, int, int, str]:
        kind = feature.get("type")
        return (
            feature.get("priority") or math.inf,
            type_order.index(kind) if kind in type_order else len(type_order),
            -len(descendants[feature["id"]]),
            feature["id"],
        )

    free = {pid: 0.0 for pid in per_wave}
    active = set(per_wave)
    slots: dict[str, dict[str, Any]] = {}
    open_feats = [f for f in feats if not f.get("blocked_on") and f["id"] not in finished]
    while active:
        person = min(active, key=lambda pid: (free[pid] / per_wave[pid], pid))
        now = free[person]
        options = []
        for feature in open_feats:
            fid = feature["id"]
            if fid in slots or feature.get("owner", "either") not in (person, "either"):
                continue
            if any(dep not in slots for dep in hard[fid]):
                continue
            start = max([now, *(to_person(slots[d], per_wave, person) for d in hard[fid])])
            if (start + weeks[fid]) / per_wave[person] > horizon + 1e-9:
                continue
            options.append(
                (start > now + 1e-9, start if start > now else 0.0, rank(feature), feature)
            )
        if not options:
            active.discard(person)
            continue
        _, _, _, chosen = min(options, key=lambda o: o[:3])
        fid = chosen["id"]
        start = max([now, *(to_person(slots[d], per_wave, person) for d in hard[fid])])
        finish = start + weeks[fid]
        free[person] = finish
        slots[fid] = {
            "person": person,
            "start": start / per_wave[person],
            "finish": finish / per_wave[person],
            "wave": 1 + math.floor((start + finish) / 2 / per_wave[person] + 1e-9),
        }
        active = set(per_wave)
    return slots


def to_person(slot: dict[str, Any], per_wave: dict[str, float], person: str) -> float:
    """A dependency's finish time, converted to the waiting person's own week scale."""
    return float(slot["finish"]) * per_wave[person]


# --- the published projection ------------------------------------------------------------
def pick(source: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: source[k] for k in keys if source.get(k) not in (None, "", [])}


def public_view(plan: Plan) -> Plan:
    """Copy the allowlisted fields, and nothing else, into a new plan."""
    view: Plan = {"meta": pick(plan["meta"], PUBLIC_META)}
    view["sizes"] = {k: {"about": v["about"]} for k, v in plan["sizes"].items()}
    for key in PUBLIC_TOP:
        if plan.get(key):
            view[key] = plan[key]
    view["waves"] = [pick(wave, PUBLIC_WAVE) for wave in plan.get("waves") or []]
    view["pillars"] = []
    for pillar in plan["pillars"]:
        out_pillar = pick(pillar, PUBLIC_GROUP)
        out_pillar["modules"] = []
        for module in pillar["modules"]:
            out_module = pick(module, PUBLIC_GROUP)
            out_module["features"] = []
            for feature in module["features"]:
                out_feature = pick(feature, PUBLIC_FEATURE)
                out_module["features"].append(out_feature)
            out_pillar["modules"].append(out_module)
        view["pillars"].append(out_pillar)
    return view


# --- small text helpers ------------------------------------------------------------------
def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def mermaid_label(text: str) -> str:
    return text.replace('"', "'").replace("#", "no. ")


def node_id(fid: str) -> str:
    return fid.replace(".", "_")


def wave_label(wave: int | None) -> str:
    return f"Wave {wave}" if wave else LATER


def deps_text(feature: Feature) -> str:
    deps = feature.get("depends_on") or []
    if not deps:
        return "none"
    return ", ".join(f"{d['id']} ({KIND_LABEL[d['kind']]})" for d in deps)


def status_key(feature: Feature) -> str:
    return "done" if feature.get("done") else feature["status"]


def status_text(feature: Feature) -> str:
    label = SHOWN_STATUS[status_key(feature)]
    issues = feature.get("issues") or []
    if issues:
        label += " (" + ", ".join(f"#{n}" for n in issues) + ")"
    return label


def as_lines(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, dict):
        return [f"{k}: {v}" for k, v in value.items()]
    return [str(value)]


# --- Mermaid -----------------------------------------------------------------------------
def mermaid_architecture(arch: dict[str, Any]) -> str:
    lines = ["flowchart TB"]
    lines.append("    classDef today fill:#ffffff,stroke:#333333,color:#111111")
    lines.append("    classDef planned fill:#e3fff0,stroke:#176246,color:#111111")
    lines.append(
        "    classDef waiting fill:#ffffff,stroke:#a63732,color:#111111,stroke-dasharray: 5 4"
    )
    for group in arch["groups"]:
        lines.append(f'    subgraph {group["id"]}["{mermaid_label(group["title"])}"]')
        for node in group["nodes"]:
            text = mermaid_label(node["label"])
            if node.get("items"):
                text += "<br/>" + ", ".join(node["items"])
            lines.append(f'        {node["id"]}["{text}"]:::{node.get("state", "today")}')
        lines.append("    end")
    for edge in arch["edges"]:
        arrow = "-.->" if edge.get("optional") else "-->"
        lines.append(f"    {edge['from']} {arrow} {edge['to']}")
    return "\n".join(lines)


def mermaid_workflow(flow: dict[str, Any]) -> str:
    lines = ["flowchart LR", "    classDef planned fill:#e3fff0,stroke:#176246,color:#111111"]
    stages = flow["stages"]
    for stage in stages:
        lines.append(f'    {stage["id"]}["{mermaid_label(stage["label"])}"]')
    for a, b in zip(stages, stages[1:], strict=False):
        lines.append(f"    {a['id']} --> {b['id']}")
    for stage in stages:
        for n, extra in enumerate(stage.get("planned") or []):
            text = mermaid_label(extra["label"]) + "<br/>" + ", ".join(extra["items"])
            lines.append(f'    {stage["id"]}p{n}["{text}"]:::planned')
            lines.append(f"    {stage['id']} -.- {stage['id']}p{n}")
    return "\n".join(lines)


def mermaid_graph(feats: list[Feature], facts: dict[str, dict[str, Any]], only: set[str]) -> str:
    lines = [
        "flowchart LR",
        "    classDef crit fill:#ffe8d6,stroke:#c2410c,color:#111111,stroke-width:2px",
    ]
    for feature in feats:
        fid = feature["id"]
        if fid not in only:
            continue
        css = ":::crit" if facts[fid]["critical"] else ""
        lines.append(f'    {node_id(fid)}["{fid}<br/>{mermaid_label(feature["title"])}"]{css}')
    for feature in feats:
        for dep in feature.get("depends_on") or []:
            if feature["id"] in only and dep["id"] in only:
                arrow = "-->" if dep["kind"] == "hard" else "-.->"
                lines.append(f"    {node_id(dep['id'])} {arrow} {node_id(feature['id'])}")
    return "\n".join(lines)


def fenced(kind: str, body: str) -> str:
    return f"```{kind}\n{body}\n```\n"


# --- Markdown: published -----------------------------------------------------------------
def checklist_line(feature: Feature) -> str:
    line = (
        f"- [{'x' if feature.get('done') else ' '}] **{feature['id']}** {feature['title']}:"
        f" {feature['outcome']}"
        f" · Depends on: {deps_text(feature)} · Size: {feature['size']}"
    )
    if feature.get("blocked_on"):
        line += f" · Waiting on a decision: {feature['blocked_on']}"
    return line


def waves_table(plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]]) -> list[str]:
    rows = ["| Wave | Theme | When it is complete | Items |", "|---:|---|---|---|"]
    for wave in plan.get("waves") or []:
        ids = [f["id"] for f in feats if facts[f["id"]]["wave"] == wave["number"]]
        rows.append(
            f"| {wave['number']} | {md_cell(wave['theme'])} | {md_cell(wave['outcome'])}"
            f" | {', '.join(ids) or '-'} |"
        )
    later = sum(1 for f in feats if facts[f["id"]]["placed"] == LATER)
    rows.append(
        f"| {LATER} | Not yet placed in a wave | Ordered by dependency only | {later} items |"
    )
    return rows


def top_unblockers(
    feats: list[Feature], facts: dict[str, dict[str, Any]], count: int
) -> list[Feature]:
    ranked = sorted(feats, key=lambda f: (-facts[f["id"]]["reach"], f["id"]))
    return [f for f in ranked[:count] if facts[f["id"]]["reach"]]


def md_public(plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]]) -> str:
    meta = plan["meta"]
    out: list[str] = [f"# {meta['title']}", ""]
    out += [f"Roadmap version {meta['version']} · {meta['date']} · baseline {meta['baseline']}", ""]
    out += [
        "This roadmap describes how Spot64 is expected to grow. It is a growth plan, not a"
        " release schedule: waves order the work by dependency and carry no dates. Each item is"
        " written so that one person can pick it up, study the code involved, plan the work and"
        " take it to completion. A visual version with a filterable feature explorer is in"
        " [roadmap.html](roadmap.html); GitHub shows that file as source, so open it from a"
        " checkout or from the project's pages site.",
        "",
        "## Contents",
        "",
        "1. [Vision](#1-vision)",
        "2. [Principles every item keeps](#2-principles-every-item-keeps)",
        "3. [Architecture](#3-architecture)",
        "4. [Workflow](#4-workflow)",
        "5. [Waves](#5-waves)",
        "6. [Feature checklist](#6-feature-checklist)",
        "7. [How to pick up an item](#7-how-to-pick-up-an-item)",
        "8. [Outside this plan](#8-outside-this-plan)",
        "9. [Earlier item IDs](#9-earlier-item-ids)",
        "10. [Roadmap changes](#10-roadmap-changes)",
        "",
        "## 1. Vision",
        "",
        plan["vision"].strip(),
        "",
        "## 2. Principles every item keeps",
        "",
    ]
    for n, principle in enumerate(plan["principles"], 1):
        out.append(f"{n}. **{principle['title']}** {principle['text']}")
    arch = plan["architecture"]
    out += ["", "## 3. Architecture", "", arch["intro"].strip(), ""]
    out += [fenced("mermaid", mermaid_architecture(arch)), arch["legend"].strip(), ""]
    flow = plan["workflow"]
    out += ["## 4. Workflow", "", flow["intro"].strip(), ""]
    out += [fenced("mermaid", mermaid_workflow(flow))]
    out += ["## 5. Waves", "", plan["waves_intro"].strip(), ""]
    out += waves_table(plan, feats, facts)
    path = facts["_"]["critical_path"]
    out += ["", "### The longest dependency chain", ""]
    if path:
        out += [
            "These items form the longest chain of required dependencies still to be built."
            " A delay to any of them delays everything after it in the chain.",
            "",
            fenced("mermaid", mermaid_graph(feats, facts, set(path))),
        ]
    else:
        out += [facts["_"]["no_chain"], ""]
    out += [
        "### Items that unblock the most work",
        "",
        "| Item | Unblocks directly | Unblocks in total | Status |",
        "|---|---:|---:|---|",
    ]
    for feature in top_unblockers(feats, facts, 10):
        calc = facts[feature["id"]]
        out.append(
            f"| {feature['id']} {md_cell(feature['title'])} | {len(calc['unlocks'])}"
            f" | {calc['reach']} | {calc['ready']} |"
        )
    out += ["", "## 6. Feature checklist", ""]
    out += [
        "One line per feature: `ID Title: outcome · Depends on · Size`. A dependency marked"
        " (required) must be finished before the feature can start; one marked (helpful) makes"
        " the work easier but does not hold it up. Sizes: "
        + "; ".join(f"**{k}** {v['about']}" for k, v in plan["sizes"].items())
        + ". A box is ticked when the feature is merged and released.",
        "",
    ]
    for pillar in plan["pillars"]:
        out += [f"### {pillar['id']} · {pillar['title']}", "", pillar["summary"], ""]
        for module in pillar["modules"]:
            out += [f"#### {module['id']} · {module['title']}", "", module["summary"], ""]
            out += [checklist_line(f) for f in module["features"]]
            out.append("")
    out += ["## 7. How to pick up an item", ""]
    for n, step in enumerate(plan["pickup"], 1):
        out.append(f"{n}. **{step['title']}** {step['text']}")
    out += ["", "## 8. Outside this plan", "", plan["outside_intro"].strip(), ""]
    out += [f"- {item}" for item in plan["outside_plan"]]
    out += ["", "## 9. Earlier item IDs", "", plan["earlier_intro"].strip(), ""]
    out += ["| Earlier ID | Now |", "|---|---|"]
    mapping: dict[str, str] = {}
    for feature in feats:
        for old in feature.get("earlier_ids") or []:
            mapping[old] = f"{feature['id']} {feature['title']}"
    for item in plan.get("set_aside") or []:
        mapping[item["earlier_id"]] = f"Set aside: {item['reason']}"
    for old in sorted(mapping, key=earlier_key):
        out.append(f"| {old} | {md_cell(mapping[old])} |")
    out += ["", "## 10. Roadmap changes", "", "| Version | Date | Change |", "|---|---|---|"]
    for change in plan["changes"]:
        out.append(f"| {change['version']} | {change['date']} | {md_cell(change['change'])} |")
    return "\n".join(out).rstrip() + "\n"


def earlier_key(old: str) -> tuple[str, int, int]:
    match = re.match(r"([A-Z])(\d+)\.(\d+)", old)
    return (match[1], int(match[2]), int(match[3])) if match else (old, 0, 0)


# --- Markdown: full ----------------------------------------------------------------------
def md_table(table: dict[str, Any]) -> list[str]:
    cols = table["columns"]
    rows = ["| " + " | ".join(c["label"] for c in cols) + " |", "|" + "---|" * len(cols)]
    for row in table["rows"]:
        cells = []
        for col in cols:
            value = row.get(col["key"], "")
            cells.append(md_cell(", ".join(map(str, value)) if isinstance(value, list) else value))
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def mermaid_gantt(plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]]) -> str:
    capacity = plan["local"]["capacity"]
    names = {p["id"]: p["name"] for p in capacity["people"]}
    lines = [
        "gantt",
        "    dateFormat X",
        "    axisFormat %s",
        "    title Waves by person, in waves",
    ]
    for pid, name in names.items():
        lines.append(f"    section {name}")
        mine = [f for f in feats if (facts[f["id"]]["slot"] or {}).get("person") == pid]
        for feature in sorted(mine, key=lambda f: facts[f["id"]]["slot"]["start"]):
            slot = facts[feature["id"]]["slot"]
            tag = "crit, " if facts[feature["id"]]["critical"] else ""
            start, finish = round(slot["start"] * 100), round(slot["finish"] * 100)
            lines.append(f"    {feature['id']} :{tag}{node_id(feature['id'])}, {start}, {finish}")
    return "\n".join(lines)


def md_local(plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]]) -> str:
    meta, local = plan["meta"], plan["local"]
    fields = local["feature_fields"]
    out = [f"# {local['title']}", ""]
    out += [
        f"Plan version {meta['version']} · {meta['date']} · based on `{meta['based_on_sha']}`"
        f" · baseline {meta['baseline']}",
        "",
        local["banner"].strip(),
        "",
    ]
    for section in local.get("sections_before") or []:
        out += [f"## {section['title']}", "", section["body"].strip(), ""]
    out += ["## Counts", ""]
    for facet in [{"key": "_pillar", "label": "Pillar"}, *[f for f in fields if f.get("filter")]]:
        tally: dict[str, int] = defaultdict(int)
        for feature in feats:
            tally[str(feature.get(facet["key"], "-"))] += 1
        out.append(
            f"- **By {facet['label'].lower()}:** " + ", ".join(f"{k} {v}" for k, v in tally.items())
        )
    grid: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    kinds: list[str] = []
    for feature in feats:
        kind = str(feature.get(local["count_by"], "-"))
        grid[feature["_pillar"]][kind] += 1
        if kind not in kinds:
            kinds.append(kind)
    out += [
        "",
        "| Pillar | " + " | ".join(kinds) + " | Total |",
        "|---|" + "---:|" * (len(kinds) + 1),
    ]
    for pillar in plan["pillars"]:
        row = grid[pillar["id"]]
        cells = " | ".join(str(row[k]) for k in kinds)
        out.append(f"| {pillar['id']} {pillar['title']} | {cells} | {sum(row.values())} |")
    path = facts["_"]["critical_path"]
    out += [
        "",
        "## Critical path",
        "",
        f"Longest chain of hard dependencies still to build: {facts['_']['critical_weeks']:g}"
        " person-weeks.",
        "",
        " → ".join(path) or facts["_"]["no_chain"],
        "",
        f"{facts['_']['no_graph']}\n"
        if facts["_"]["no_graph"]
        else fenced(
            "mermaid",
            mermaid_graph(
                feats, facts, {f["id"] for f in feats if not facts[f["id"]]["standalone"]}
            ),
        ),
        "## Wave timeline",
        "",
    ]
    out += waves_table(plan, feats, facts)
    out += ["", fenced("mermaid", mermaid_gantt(plan, feats, facts))]
    out += [
        "### Allocation",
        "",
        "| Wave | Person | Feature | Size | Person-weeks | Starts | Ends |",
        "|---:|---|---|---|---:|---:|---:|",
    ]
    names = {p["id"]: p["name"] for p in local["capacity"]["people"]}
    placed = [f for f in feats if facts[f["id"]]["slot"]]
    for feature in sorted(placed, key=lambda f: (facts[f["id"]]["slot"]["finish"], f["id"])):
        slot = facts[feature["id"]]["slot"]
        out.append(
            f"| {slot['wave']} | {names[slot['person']]}"
            f" | {feature['id']} {md_cell(feature['title'])} | {feature['size']}"
            f" | {facts[feature['id']]['weeks']:g} | {slot['start']:.2f} | {slot['finish']:.2f} |"
        )
    for table in local.get("tables") or []:
        out += ["", f"## {table['title']}", "", (table.get("intro") or "").strip(), ""]
        out += md_table(table)
        if table.get("outro"):
            out += ["", table["outro"].strip()]
    for section in local.get("sections_after") or []:
        out += ["", f"## {section['title']}", "", section["body"].strip()]
    out += ["", "## Feature records", ""]
    for pillar in plan["pillars"]:
        out += [f"### {pillar['id']} · {pillar['title']}", "", pillar["summary"], ""]
        for module in pillar["modules"]:
            out += [f"#### {module['id']} · {module['title']}", "", module["summary"], ""]
            for feature in module["features"]:
                out += md_record(plan, feature, facts[feature["id"]], fields)
    out += ["## Earlier items set aside", "", "| Earlier ID | Title | Reason |", "|---|---|---|"]
    for item in plan.get("set_aside") or []:
        out.append(
            f"| {item['earlier_id']} | {md_cell(item['title'])} | {md_cell(item['reason'])} |"
        )
    return "\n".join(out).rstrip() + "\n"


def md_record(
    plan: Plan, feature: Feature, calc: dict[str, Any], fields: list[dict[str, Any]]
) -> list[str]:
    about = plan["sizes"][feature["size"]]
    out = [f"##### {feature['id']} · {feature['title']}", ""]
    out.append(f"- **User outcome:** {feature['outcome']}")
    out.append(f"- **Size:** {feature['size']} ({about['weeks']:g} person-weeks, {about['about']})")
    out.append(f"- **Board status:** {status_text(feature)} · **Readiness:** {calc['ready']}")
    if feature.get("blocked_on"):
        out.append(f"- **Waiting on a decision:** {feature['blocked_on']}")
    out.append(f"- **Depends on:** {deps_text(feature)}")
    out.append(f"- **Unlocks:** {', '.join(calc['unlocks']) or 'nothing'}")
    coupling = "standalone" if calc["standalone"] else "dependent"
    crit = " · on the critical path" if calc["critical"] else ""
    out.append(f"- **Coupling:** {coupling} · layer {calc['layer']} · {calc['placed']}{crit}")
    if feature.get("earlier_ids"):
        out.append(f"- **Replaces earlier items:** {', '.join(feature['earlier_ids'])}")
    for key, label in (*PUBLIC_DETAILS, *((f["key"], f["label"]) for f in fields)):
        value = feature.get(key)
        if value in (None, "", []):
            continue
        lines = as_lines(value)
        if len(lines) == 1 and not isinstance(value, list):
            out.append(f"- **{label}:** {lines[0]}")
        else:
            out.append(f"- **{label}:**")
            out += [f"  - {line}" for line in lines]
    out.append("")
    return out


# --- SVG ---------------------------------------------------------------------------------
def wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1].rstrip() + "…"


def svg_architecture(arch: dict[str, Any]) -> str:
    width, pad, band_gap, node_h = 1120, 18, 34, 62
    bands: list[str] = []
    boxes: list[str] = []
    centre: dict[str, tuple[float, float, float]] = {}
    y = 8.0
    for group in arch["groups"]:
        nodes = group["nodes"]
        band_h = node_h + 46
        bands.append(
            f'<rect class="band" x="4" y="{y}" width="{width - 8}" height="{band_h}" rx="10"/>'
        )
        bands.append(
            f'<text class="band-title" x="{pad}" y="{y + 20}">{esc(group["title"])}</text>'
        )
        slot = (width - 2 * pad) / len(nodes)
        node_w = min(slot - 16, 250)
        for n, node in enumerate(nodes):
            x = pad + slot * n + (slot - node_w) / 2
            top = y + 30
            state = node.get("state", "today")
            boxes.append(
                f'<rect class="box {state}" x="{x:.1f}" y="{top}" width="{node_w:.1f}"'
                f' height="{node_h}" rx="7"/>'
            )
            lines = wrap(node["label"], int(node_w / 6.6))[:2]
            room = node_h - (18 if node.get("items") else 0)
            base = top + room / 2 - 7.5 * (len(lines) - 1) + 4.5
            for k, line in enumerate(lines):
                boxes.append(
                    f'<text class="box-label" x="{x + node_w / 2:.1f}" y="{base + 15 * k:.1f}">'
                    f"{esc(line)}</text>"
                )
            if node.get("items"):
                boxes.append(
                    f'<text class="box-items" x="{x + node_w / 2:.1f}" y="{top + node_h - 9}">'
                    f"{esc(clip(', '.join(node['items']), int(node_w / 5.6)))}</text>"
                )
            centre[node["id"]] = (x + node_w / 2, top, top + node_h)
        y += band_h + band_gap
    # Edges are drawn under the boxes, so a long edge passes behind the bands it crosses.
    edges: list[str] = []
    for edge in arch["edges"]:
        (x1, _, bot1), (x2, top2, _) = centre[edge["from"]], centre[edge["to"]]
        a, b = (x1, bot1), (x2, top2 - 5)
        bend = (b[1] - a[1]) / 2
        css = "edge optional" if edge.get("optional") else "edge"
        edges.append(
            f'<path class="{css}" marker-end="url(#arrow)" d="M{a[0]:.1f},{a[1]:.1f}'
            f" C{a[0]:.1f},{a[1] + bend:.1f} {b[0]:.1f},{b[1] - bend:.1f}"
            f' {b[0]:.1f},{b[1]:.1f}"/>'
        )
    height = y - band_gap + 8
    return (
        f'<svg class="diagram" viewBox="0 0 {width} {height:.0f}" role="img"'
        ' aria-label="Architecture">'
        f"{ARROW_DEF}{''.join(bands)}{''.join(edges)}{''.join(boxes)}</svg>"
    )


ARROW_DEF = (
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7"'
    ' markerHeight="7" orient="auto-start-reverse">'
    '<path class="arrow-head" d="M0,0 L10,5 L0,10 z"/>'
    "</marker></defs>"
)


def svg_workflow(flow: dict[str, Any]) -> str:
    stages = flow["stages"]
    slot, box_w, box_h, top = 150, 132, 58, 10
    width = slot * len(stages) + 10
    parts: list[str] = []
    deepest = max(len(s.get("planned") or []) for s in stages)
    for n, stage in enumerate(stages):
        x = 8 + slot * n
        parts.append(
            f'<rect class="box today" x="{x}" y="{top}" width="{box_w}" height="{box_h}" rx="7"/>'
        )
        lines = wrap(stage["label"], 19)[:3]
        base = top + box_h / 2 - 7.5 * (len(lines) - 1) + 4
        for k, line in enumerate(lines):
            parts.append(
                f'<text class="box-label" x="{x + box_w / 2}" y="{base + 15 * k:.1f}">'
                f"{esc(line)}</text>"
            )
        if n < len(stages) - 1:
            parts.append(
                f'<path class="edge" marker-end="url(#arrow)" d="M{x + box_w},{top + box_h / 2}'
                f' L{x + slot - 5},{top + box_h / 2}"/>'
            )
        y = top + box_h + 22
        for extra in stage.get("planned") or []:
            parts.append(
                f'<path class="edge optional" d="M{x + box_w / 2},{y - 22} L{x + box_w / 2},{y}"/>'
            )
            parts.append(
                f'<rect class="box planned" x="{x}" y="{y}" width="{box_w}" height="76" rx="7"/>'
            )
            for k, line in enumerate(wrap(extra["label"], 20)[:3]):
                parts.append(
                    f'<text class="box-label" x="{x + box_w / 2}" y="{y + 18 + 14 * k}">'
                    f"{esc(line)}</text>"
                )
            parts.append(
                f'<text class="box-items" x="{x + box_w / 2}" y="{y + 67}">'
                f"{esc(clip(', '.join(extra['items']), 22))}</text>"
            )
            y += 98
    height = top + box_h + 22 + 98 * deepest
    return (
        f'<svg class="diagram" viewBox="0 0 {width} {height}" role="img" aria-label="Workflow">'
        f"{ARROW_DEF}{''.join(parts)}</svg>"
    )


def svg_graph(feats: list[Feature], facts: dict[str, dict[str, Any]], pillars: list[str]) -> str:
    """A layered drawing of every feature that has a dependency or a dependent."""
    nodes = [f for f in feats if not facts[f["id"]]["standalone"]]
    if not nodes:
        # No feature depends on another: an empty drawing keeps the page script's hooks.
        return (
            '<svg id="graph" width="0" height="0" role="img" aria-label="Dependency graph"></svg>'
        )
    by_id = {f["id"]: f for f in nodes}
    columns: dict[int, list[str]] = defaultdict(list)
    for feature in nodes:
        columns[facts[feature["id"]]["column"]].append(feature["id"])
    for ids in columns.values():
        ids.sort(key=lambda fid: (pillars.index(by_id[fid]["_pillar"]), fid))
    before = {f["id"]: [d["id"] for d in f.get("depends_on") or []] for f in nodes}
    after = {fid: [n for n in facts[fid]["unlocks"] if n in by_id] for fid in by_id}

    def place() -> dict[str, float]:
        return {fid: (i + 0.5) / len(ids) for ids in columns.values() for i, fid in enumerate(ids)}

    for sweep in range(8):
        where = place()
        links = before if sweep % 2 == 0 else after
        order = sorted(columns) if sweep % 2 == 0 else sorted(columns, reverse=True)
        for col in order:
            ids = columns[col]
            ids.sort(
                key=lambda fid: (
                    sum(where[n] for n in links[fid]) / len(links[fid])
                    if links[fid]
                    else where[fid],
                    fid,
                )
            )
            where.update({fid: (i + 0.5) / len(ids) for i, fid in enumerate(ids)})
    node_w, node_h, col_w, row_h, pad = 196, 40, 252, 50, 12
    tallest = max(len(ids) for ids in columns.values())
    height = pad * 2 + tallest * row_h
    width = pad * 2 + (max(columns) + 1) * col_w - (col_w - node_w)
    xy: dict[str, tuple[float, float]] = {}
    for col, ids in columns.items():
        offset = (tallest - len(ids)) * row_h / 2
        for i, fid in enumerate(ids):
            xy[fid] = (pad + col * col_w, pad + offset + i * row_h)
    edges: list[str] = []
    for fid in by_id:
        for dep in by_id[fid].get("depends_on") or []:
            (x1, y1), (x2, y2) = xy[dep["id"]], xy[fid]
            a, b = (x1 + node_w, y1 + node_h / 2), (x2, y2 + node_h / 2)
            mid = (b[0] - a[0]) / 2
            css = f"dep {dep['kind']}"
            if facts[fid]["critical"] and facts[dep["id"]]["critical"] and dep["kind"] == "hard":
                css += " crit"
            edges.append(
                f'<path class="{css}" data-from="{dep["id"]}" data-to="{fid}" d="M{a[0]},{a[1]}'
                f' C{a[0] + mid},{a[1]} {b[0] - mid},{b[1]} {b[0]},{b[1]}"/>'
            )
    boxes: list[str] = []
    for fid, (x, y) in xy.items():
        feature = by_id[fid]
        css = f"node {feature['_pillar'].lower()}" + (" crit" if facts[fid]["critical"] else "")
        boxes.append(
            f'<g class="{css}" data-id="{fid}" tabindex="0" role="button"'
            f' aria-label="{esc(fid)} {esc(feature["title"])}">'
            f"<title>{esc(fid)} {esc(feature['title'])}</title>"
            f'<rect x="{x}" y="{y}" width="{node_w}" height="{node_h}" rx="6"/>'
            f'<rect class="stripe" x="{x}" y="{y}" width="5" height="{node_h}" rx="2"/>'
            f'<text class="nid" x="{x + 13}" y="{y + 15}">{fid}</text>'
            f'<text class="ntitle" x="{x + 13}" y="{y + 31}">'
            f"{esc(clip(feature['title'], 30))}</text></g>"
        )
    return (
        f'<svg id="graph" viewBox="0 0 {width} {height}" width="{width}" height="{height}"'
        f' role="img" aria-label="Dependency graph">{"".join(edges)}{"".join(boxes)}</svg>'
    )


def svg_lanes(plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]]) -> str:
    """Who works on what, drawn to scale. Only the full tier calls this."""
    capacity = plan["local"]["capacity"]
    people = capacity["people"]
    horizon = capacity["horizon_waves"]
    width, left, lane_h, top = 1120, 110, 54, 30
    scale = (width - left - 10) / horizon
    parts: list[str] = []
    for wave in range(horizon + 1):
        x = left + wave * scale
        parts.append(
            f'<path class="tick" d="M{x:.1f},{top - 8} L{x:.1f},{top + lane_h * len(people)}"/>'
        )
        if wave < horizon:
            label = (plan["waves"][wave].get("when") if wave < len(plan["waves"]) else "") or ""
            parts.append(
                f'<text class="band-title" x="{x + 6:.1f}" y="{top - 12}">Wave {wave + 1}'
                f"{' · ' + esc(label) if label else ''}</text>"
            )
    for row, person in enumerate(people):
        y = top + row * lane_h
        parts.append(f'<text class="lane-name" x="6" y="{y + 30}">{esc(person["name"])}</text>')
        for feature in feats:
            slot = facts[feature["id"]]["slot"]
            if not slot or slot["person"] != person["id"]:
                continue
            x = left + slot["start"] * scale
            w = (slot["finish"] - slot["start"]) * scale - 3
            crit = " crit" if facts[feature["id"]]["critical"] else ""
            label = esc(clip(feature["title"], max(4, int(w / 6.2))))
            # The nested svg clips both labels to the bar, however short the bar is.
            parts.append(
                f'<g class="lane {feature["_pillar"].lower()}{crit}" data-id="{feature["id"]}">'
                f"<title>{esc(feature['id'])} {esc(feature['title'])}</title>"
                f'<rect x="{x:.1f}" y="{y + 8}" width="{w:.1f}" height="{lane_h - 16}" rx="5"/>'
                f'<svg x="{x:.1f}" y="{y + 8}" width="{max(w - 2, 1):.1f}" height="{lane_h - 16}">'
                f'<text class="nid" x="6" y="16">{feature["id"]}</text>'
                f'<text class="ntitle" x="6" y="30">{label}</text></svg></g>'
            )
    height = top + lane_h * len(people) + 6
    return (
        f'<svg class="diagram" viewBox="0 0 {width} {height}" role="img" aria-label="Allocation">'
        f"{''.join(parts)}</svg>"
    )


# --- HTML --------------------------------------------------------------------------------
def explorer_rows(
    plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]], extra: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    titles = {p["id"]: p["title"] for p in plan["pillars"]}
    rows = []
    for feature in feats:
        calc = facts[feature["id"]]
        details: list[list[Any]] = [["Outcome", feature["outcome"]]]
        details.append(["Depends on", deps_text(feature)])
        details.append(["Unlocks", ", ".join(calc["unlocks"]) or "nothing"])
        if feature.get("blocked_on"):
            details.append(["Waiting on a decision", feature["blocked_on"]])
        if feature.get("earlier_ids"):
            details.append(["Earlier IDs", ", ".join(feature["earlier_ids"])])
        for key, label in (*PUBLIC_DETAILS, *((f["key"], f["label"]) for f in extra)):
            value = feature.get(key)
            if value not in (None, "", []):
                details.append(
                    [label, as_lines(value) if isinstance(value, list | dict) else str(value)]
                )
        facets = {
            "Pillar": f"{feature['_pillar']} {titles[feature['_pillar']]}",
            "Status": SHOWN_STATUS[status_key(feature)],
            "Readiness": calc["ready"],
            "Size": feature["size"],
            "Coupling": "Standalone" if calc["standalone"] else "Dependent",
            "Wave": calc["placed"],
        }
        for field in extra:
            if field.get("filter") and feature.get(field["key"]):
                facets[field["label"]] = str(feature[field["key"]])
        rows.append(
            {
                "id": feature["id"],
                "pillar": feature["_pillar"],
                "title": feature["title"],
                "status": status_text(feature),
                "critical": calc["critical"],
                "facets": facets,
                "details": details,
                "deps": [d["id"] for d in feature.get("depends_on") or []],
            }
        )
    return rows


def html_page(
    plan: Plan, feats: list[Feature], facts: dict[str, dict[str, Any]], full: bool
) -> str:
    meta = plan["meta"]
    local = plan.get("local") or {}
    extra = local.get("feature_fields", []) if full else []
    pillars = [p["id"] for p in plan["pillars"]]
    title = local["title"] if full else meta["title"]
    stamp = f"Version {meta['version']} · {meta['date']} · baseline {meta['baseline']}"
    if full:
        stamp += f" · based on {meta['based_on_sha'][:7]}"
    count = len(feats)
    ready = sum(1 for f in feats if facts[f["id"]]["ready"] == "Ready")
    placed = sum(1 for f in feats if facts[f["id"]]["wave"])
    path = facts["_"]["critical_path"]
    tiles = [
        (len(pillars), "pillars"),
        (sum(len(p["modules"]) for p in plan["pillars"]), "modules"),
        (count, "features"),
        (ready, "ready to start"),
        (sum(1 for f in feats if status_key(f) in ("planned", "partial")), "started or planned"),
        (len(path), "on the longest chain"),
        (placed, "placed in a wave"),
    ]
    body: list[str] = []
    body.append(
        f'<header class="top"><div><p class="kicker">{esc(stamp)}</p><h1>{esc(title)}</h1></div>'
        '<button id="theme" type="button" aria-label="Switch colour theme">Theme</button></header>'
    )
    nav = [("vision", "Vision"), ("pillars", "Pillars"), ("architecture", "Architecture")]
    nav += [("workflow", "Workflow"), ("graph-section", "Dependencies"), ("waves", "Waves")]
    nav += [("explorer", "Features")]
    if full:
        nav += [(f"t{n}", t["nav"]) for n, t in enumerate(local.get("tables") or [])]
    body.append("<nav>" + "".join(f'<a href="#{a}">{esc(b)}</a>' for a, b in nav) + "</nav>")
    if full:
        body.append(f'<p class="banner">{esc(local["banner"])}</p>')
    body.append(
        f'<section id="vision"><h2>Vision</h2><p class="lede">{esc(plan["vision"].strip())}</p>'
    )
    body.append(
        '<div class="tiles">'
        + "".join(
            f'<div class="tile"><b>{n}</b><span>{esc(label)}</span></div>' for n, label in tiles
        )
        + "</div>"
    )
    body.append('<ol class="principles">')
    for principle in plan["principles"]:
        body.append(f"<li><b>{esc(principle['title'])}</b> {esc(principle['text'])}</li>")
    body.append("</ol></section>")

    body.append('<section id="pillars"><h2>Pillars</h2><div class="pillars">')
    for pillar in plan["pillars"]:
        mine = [f for f in feats if f["_pillar"] == pillar["id"]]
        tally = {k: sum(1 for f in mine if status_key(f) == k) for k in SHOWN_STATUS}
        bar = "".join(
            f'<i class="s-{k}" style="flex:{v}" title="{esc(SHOWN_STATUS[k])}: {v}"></i>'
            for k, v in tally.items()
            if v
        )
        modules = "".join(
            f"<li><span>{esc(m['id'].split('.')[1])}</span> {esc(m['title'])}"
            f" <em>{len(m['features'])}</em></li>"
            for m in pillar["modules"]
        )
        body.append(
            f'<article class="pillar {pillar["id"].lower()}" data-pillar="{pillar["id"]}">'
            f"<h3><span>{pillar['id']}</span> {esc(pillar['title'])}</h3>"
            f"<p>{esc(pillar['summary'])}</p>"
            f'<ul>{modules}</ul><div class="bar">{bar}</div>'
            f'<p class="count">{len(mine)} features · '
            + " · ".join(f"{v} {SHOWN_STATUS[k].lower()}" for k, v in tally.items() if v)
            + "</p></article>"
        )
    body.append("</div></section>")

    arch, flow = plan["architecture"], plan["workflow"]
    body.append(
        f'<section id="architecture"><h2>Architecture</h2><p>{esc(arch["intro"].strip())}</p>'
        f'<div class="scroll">{svg_architecture(arch)}</div><p class="legend">'
        '<span class="key today"></span>exists today <span class="key planned"></span>planned'
        ' <span class="key waiting"></span>waiting on a decision · dashed arrows are optional'
        " components or actions the player starts</p></section>"
    )
    body.append(
        f'<section id="workflow"><h2>Workflow</h2><p>{esc(flow["intro"].strip())}</p>'
        f'<div class="scroll">{svg_workflow(flow)}</div></section>'
    )
    shelf = "".join(
        f'<button class="chip {f["_pillar"].lower()}" data-id="{f["id"]}" type="button">'
        f"<b>{f['id']}</b> {esc(clip(f['title'], 34))}</button>"
        for f in feats
        if facts[f["id"]]["standalone"]
    )
    keys = "".join(
        f'<button class="chip {p["id"].lower()}" data-pillar-filter="{p["id"]}" type="button">'
        f"<b>{p['id']}</b> {esc(p['title'])}</button>"
        for p in plan["pillars"]
    )
    chain = (
        "The longest chain of required dependencies still to be built is highlighted:"
        f" {esc(' → '.join(path))}."
        if path
        else esc(facts["_"]["no_chain"])
    )
    if facts["_"]["no_graph"]:
        # The empty drawing stays in the page, unframed, because the page script looks it up.
        graph = f"<p>{esc(facts['_']['no_graph'])}</p>{svg_graph(feats, facts, pillars)}"
    else:
        graph = (
            "<p>Every feature that depends on another, or that another depends on. Solid lines"
            " are required, dashed lines are helpful but not required."
            f" {chain} Select a feature to see what it needs and what it unblocks.</p>"
            f'<div class="chips" id="graph-keys">{keys}</div>'
            f'<div class="scroll graph">{svg_graph(feats, facts, pillars)}</div>'
        )
    body.append(
        f'<section id="graph-section"><h2>Dependencies</h2>{graph}'
        "<h3>Standalone features</h3><p>No dependencies in either direction; any of these can"
        " start at"
        f' any time.</p><div class="chips">{shelf}</div></section>'
    )

    body.append(
        f'<section id="waves"><h2>Waves</h2><p>{esc((plan.get("waves_intro") or "").strip())}</p>'
    )
    if full:
        body.append(f'<div class="scroll">{svg_lanes(plan, feats, facts)}</div>')
    body.append('<div class="waves">')
    for wave in plan.get("waves") or []:
        mine = [f for f in feats if facts[f["id"]]["wave"] == wave["number"]]
        when = f" · {wave['when']}" if full and wave.get("when") else ""
        chips = "".join(
            f'<button class="chip {f["_pillar"].lower()}" data-id="{f["id"]}" type="button">'
            f"<b>{f['id']}</b> {esc(f['title'])}</button>"
            for f in mine
        )
        body.append(
            f'<article class="wave"><h3>Wave {wave["number"]}{esc(when)}</h3>'
            f'<p class="theme">{esc(wave["theme"])}</p>'
            f'<p>{esc(wave["outcome"])}</p><div class="chips col">{chips}</div></article>'
        )
    later = [f for f in feats if facts[f["id"]]["placed"] == LATER]
    by_layer: dict[int, int] = defaultdict(int)
    for feature in later:
        by_layer[facts[feature["id"]]["layer"]] += 1
    layers = ", ".join(f"layer {k}: {v}" for k, v in sorted(by_layer.items()))
    body.append(
        f'<article class="wave later"><h3>{LATER}</h3><p class="theme">Not yet placed in a wave</p>'
        f"<p>{len(later)} features, ordered by dependency only ({esc(layers)}). A layer holds the"
        " features whose required dependencies all sit in earlier layers. Use the feature explorer"
        " to browse them.</p></article></div></section>"
    )

    body.append(
        '<section id="explorer"><h2>Feature explorer</h2><div class="controls">'
        '<input id="search" type="search" placeholder="Search by ID or words"'
        ' aria-label="Search features">'
        '<button id="reset" type="button">Clear filters</button><span id="shown"></span></div>'
        '<div id="facets"></div><div id="rows"></div></section>'
    )
    if full:
        for n, table in enumerate(local.get("tables") or []):
            body.append(
                f'<section id="t{n}"><h2>{esc(table["title"])}</h2>'
                f"<p>{esc((table.get('intro') or '').strip())}</p>"
            )
            body.append(html_table(table))
            if table.get("outro"):
                body.append(f"<p>{esc(table['outro'].strip())}</p>")
            body.append("</section>")
        for section in [
            *(local.get("sections_before") or []),
            *(local.get("sections_after") or []),
        ]:
            body.append(
                f"<section><h2>{esc(section['title'])}</h2>{html_prose(section['body'])}</section>"
            )
    else:
        body.append('<section id="pickup"><h2>How to pick up an item</h2><ol class="principles">')
        for step in plan["pickup"]:
            body.append(f"<li><b>{esc(step['title'])}</b> {esc(step['text'])}</li>")
        body.append("</ol></section>")
    body.append(
        f"<footer>{esc(meta['title'])} · {esc(stamp)}"
        " · one self-contained file, no network requests</footer>"
    )
    wave_names = [wave_label(w["number"]) for w in plan.get("waves") or []]
    order = {
        "Status": list(SHOWN_STATUS.values()),
        "Readiness": ["Ready", "Needs earlier items", "Waiting on a decision", DONE],
        "Size": list(plan["sizes"]),
        "Coupling": ["Standalone", "Dependent"],
        "Wave": [*wave_names, LATER, DONE],
    }
    data = {"rows": explorer_rows(plan, feats, facts, extra), "order": order}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main>"
        + "\n".join(body)
        + f'</main><script id="data" type="application/json">{blob}</script>'
        + f"<script>{JS}</script></body></html>\n"
    )


def html_table(table: dict[str, Any]) -> str:
    cols = table["columns"]
    head = "".join(f"<th>{esc(c['label'])}</th>" for c in cols)
    rows = []
    for row in table["rows"]:
        cells = []
        for col in cols:
            value = row.get(col["key"], "")
            text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            if col.get("bar"):
                top = max(float(r[col["key"]]) for r in table["rows"])
                share = 100 * float(row[col["key"]]) / top
                text = f'<span class="meter"><i style="width:{share:.0f}%"></i></span> {esc(text)}'
            else:
                text = esc(text)
            cells.append(f"<td>{text}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def html_prose(body: str) -> str:
    """Paragraphs and simple lists from a Markdown-like block."""
    out: list[str] = []
    items: list[str] = []
    for block in body.strip().split("\n"):
        line = block.strip()
        marker = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", line)
        if marker:
            items.append(f"<li>{inline(marker[1])}</li>")
            continue
        if items:
            out.append("<ul>" + "".join(items) + "</ul>")
            items = []
        if line:
            out.append(f"<p>{inline(line)}</p>")
    if items:
        out.append("<ul>" + "".join(items) + "</ul>")
    return "".join(out)


def inline(text: str) -> str:
    text = esc(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", text)


ASSETS = Path(__file__).resolve().parent
CSS = (ASSETS / "roadmap.css").read_text(encoding="utf-8")
JS = (ASSETS / "roadmap.js").read_text(encoding="utf-8")


# --- leak gate and entry point -----------------------------------------------------------
def denied_terms(paths: list[Path]) -> list[str]:
    terms: list[str] = []
    for path in paths:
        terms += [
            line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
    return terms


def leaks(texts: dict[str, str], terms: list[str]) -> list[str]:
    found = []
    for name, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            found += [f"{name}:{number}: {term}" for term in terms if term.lower() in low]
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the roadmap documents from one plan.")
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="plan file (YAML)")
    parser.add_argument(
        "--deny",
        type=Path,
        action="append",
        help="file of terms, one per line, that must not appear in published output;"
        " defaults to every *.txt beside the plan",
    )
    parser.add_argument("--public-dir", type=Path, default=REPO / "docs")
    parser.add_argument("--no-local", action="store_true", help="write only the published tier")
    args = parser.parse_args()

    plan: Plan = yaml.safe_load(args.plan.read_text(encoding="utf-8"))
    try:
        feats = validate(plan, local=not args.no_local)
    except PlanError as error:
        print(f"plan is inconsistent:\n{error}", file=sys.stderr)
        return 1
    facts = derive(plan, feats)

    view = public_view(plan)
    view_feats = features_of(view)
    published = {
        "ROADMAP.md": md_public(view, view_feats, facts),
        "roadmap.html": html_page(view, view_feats, facts, full=False),
    }
    deny_files = args.deny if args.deny is not None else sorted(args.plan.parent.glob("*.txt"))
    terms = denied_terms(deny_files)
    sources = {p.name: p.read_text(encoding="utf-8") for p in sorted(ASSETS.glob("roadmap.*"))}
    sources[Path(__file__).name] = Path(__file__).read_text(encoding="utf-8")
    checked = {**published, **sources}
    found = leaks(checked, terms)
    if found:
        print("published output contains denied terms; nothing written:", file=sys.stderr)
        print("\n".join(found), file=sys.stderr)
        return 1

    local: dict[Path, str] = {}
    if not args.no_local:
        folder = args.plan.parent
        local[folder / plan["local"]["markdown"]] = md_local(plan, feats, facts)
        local[folder / plan["local"]["html"]] = html_page(plan, feats, facts, full=True)
    # Every file is built before the first one is written, so a failure leaves none changed.
    for name, text in published.items():
        (args.public_dir / name).write_text(text, encoding="utf-8")
    for path_out, text in local.items():
        path_out.write_text(text, encoding="utf-8")
    path = facts["_"]["critical_path"]
    placed = sum(1 for f in feats if facts[f["id"]]["wave"])
    print(f"{len(feats)} features, {placed} placed in waves, {len(terms)} denied terms checked")
    if path:
        print(f"longest chain: {' -> '.join(path)} ({facts['_']['critical_weeks']:g} weeks)")
    else:
        print(f"longest chain: none. {facts['_']['no_chain']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
