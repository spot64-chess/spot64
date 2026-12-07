"""Run the published conformance cases against a renderer adapter (SPEC.md section 8)."""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType
from typing import Literal, cast

from chess_lesson_spec.fixtures import (
    case_paths,
    fixture_paths,
    fixtures_directory,
    invalid_fixtures,
)
from chess_lesson_spec.models import SPEC_VERSION

type Profile = Literal["core", "board", "full"]
type Observation = dict[str, object]
type OpenLesson = Callable[[dict[str, object]], object]
type Act = Callable[[dict[str, object]], object]

PROFILES: tuple[Profile, ...] = ("core", "board", "full")

BOARD_COMMANDS = frozenset(
    {"highlight_square", "highlight_region", "highlight_piece", "draw_arrow", "animate_line"}
)
FULL_COMMANDS = BOARD_COMMANDS | {
    "dim_irrelevant_pieces",
    "draw_attack_map",
    "draw_defence_map",
    "show_ghost_piece",
    "flip_board",
    "hide_coordinates",
    "temporarily_hide_pieces",
    "compare_positions",
}
DRAWN_COMMANDS: Mapping[Profile, frozenset[str]] = {
    "core": frozenset(),
    "board": BOARD_COMMANDS,
    "full": FULL_COMMANDS,
}

_EQUAL_KEYS = frozenset(
    {
        "status",
        "reason",
        "orientation",
        "coordinates",
        "trust",
        "verdict",
        "reply",
        "state",
        "attempts_left",
    }
)
_EXPECTATION_KEYS = _EQUAL_KEYS | {"position", "texts_include", "texts_exclude", "marks", "any_of"}


class RendererLoadError(RuntimeError):
    """Raised when a renderer directory does not expose the required adapter."""


class CaseFileError(ValueError):
    """Raised when a published case file does not follow the case format."""


@dataclass(frozen=True)
class CaseFailure:
    case: str
    step: int
    message: str


@dataclass(frozen=True)
class ConformanceReport:
    profile: Profile
    case_count: int
    failures: tuple[CaseFailure, ...]

    @property
    def passed(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        claim = f"LessonSpec {_minor(SPEC_VERSION)}, {self.profile} profile"
        if self.passed:
            return f"Conformance passed: {claim}, {self.case_count} cases."
        failed = len({failure.case for failure in self.failures})
        return f"Conformance failed: {claim}, {failed} of {self.case_count} cases failed."


@dataclass(frozen=True)
class CaseStep:
    action: dict[str, object]
    expect: dict[str, object]


@dataclass(frozen=True)
class ConformanceCase:
    name: str
    lesson: dict[str, object]
    steps: tuple[CaseStep, ...]


def run_conformance(renderer_directory: Path, profile: Profile) -> ConformanceReport:
    """Run every published case that applies to ``profile`` through a renderer adapter."""
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}; choose one of {', '.join(PROFILES)}")
    open_lesson, act = _load_renderer(renderer_directory)
    cases = conformance_cases(profile)
    failures: list[CaseFailure] = []
    for case in cases:
        failures.extend(_run_case(case, open_lesson, act))
    return ConformanceReport(profile=profile, case_count=len(cases), failures=tuple(failures))


def conformance_cases(profile: Profile) -> tuple[ConformanceCase, ...]:
    """Every case for ``profile``: each valid lesson opens, each invalid one is refused
    with its reason code, then the scripted cases."""
    cases: list[ConformanceCase] = []
    for path in fixture_paths():
        cases.append(
            ConformanceCase(
                name=f"opens {path.name}",
                lesson=_read_lesson(path),
                steps=(CaseStep({"do": "open"}, {"status": "open"}),),
            )
        )
    for invalid in invalid_fixtures():
        refusal: dict[str, object] = {"status": "rejected", "reason": invalid.reason}
        cases.append(
            ConformanceCase(
                name=f"refuses invalid/{invalid.path.name}",
                lesson=_read_lesson(invalid.path),
                steps=(CaseStep({"do": "open"}, refusal),),
            )
        )
    for path in case_paths():
        cases.extend(_read_cases(path, profile))
    return tuple(cases)


def _read_lesson(path: Path) -> dict[str, object]:
    return cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))


def _read_cases(path: Path, profile: Profile) -> list[ConformanceCase]:
    document = json.loads(path.read_text(encoding="utf-8"))
    cases: list[ConformanceCase] = []
    for entry in document["cases"]:
        profiles = entry.get("profiles", list(PROFILES))
        if any(name not in PROFILES for name in profiles):
            raise CaseFileError(f"{path.name}: {entry['id']} names an unknown profile")
        if profile not in profiles:
            continue
        lesson = entry["lesson"]
        if isinstance(lesson, str):
            lesson = _read_lesson(fixtures_directory() / lesson)
        steps = tuple(CaseStep(step["action"], step.get("expect", {})) for step in entry["steps"])
        if not steps or steps[0].action.get("do") != "open":
            raise CaseFileError(f"{path.name}: {entry['id']} must start with an open action")
        for step in steps:
            _check_expectation_keys(step.expect, f"{path.name}: {entry['id']}")
        cases.append(ConformanceCase(f"{path.stem}/{entry['id']}", lesson, steps))
    return cases


def _check_expectation_keys(expect: Mapping[str, object], where: str) -> None:
    unknown = set(expect) - _EXPECTATION_KEYS
    if unknown:
        raise CaseFileError(f"{where}: unknown expectation keys {sorted(unknown)}")
    for alternative in cast(list[dict[str, object]], expect.get("any_of", [])):
        _check_expectation_keys(alternative, where)


def _run_case(case: ConformanceCase, open_lesson: OpenLesson, act: Act) -> list[CaseFailure]:
    for number, step in enumerate(case.steps, start=1):
        try:
            if step.action.get("do") == "open":
                result = open_lesson(json.loads(json.dumps(case.lesson)))
            else:
                result = act(dict(step.action))
        except Exception as error:  # an adapter failure is a conformance failure
            message = f"{step.action} raised {type(error).__name__}: {error}"
            return [CaseFailure(case.name, number, message)]
        if not isinstance(result, dict):
            message = f"{step.action} returned {type(result).__name__}, not an observation object"
            return [CaseFailure(case.name, number, message)]
        mismatch = _mismatch(step.expect, cast(Observation, result))
        if mismatch is not None:
            return [CaseFailure(case.name, number, f"after {step.action}: {mismatch}")]
    return []


def _mismatch(expect: Mapping[str, object], observed: Observation) -> str | None:
    for key, expected in expect.items():
        if key in _EQUAL_KEYS:
            if observed.get(key) != expected:
                return f"{key} expected {expected!r}, observed {observed.get(key)!r}"
        elif key == "position":
            if _placement(observed.get("position")) != _placement(expected):
                return f"position expected {expected!r}, observed {observed.get('position')!r}"
        elif key in ("texts_include", "texts_exclude"):
            texts = observed.get("texts")
            shown = texts if isinstance(texts, list) else []
            listed = cast(list[str], expected)
            if key == "texts_include":
                missing = [text for text in listed if text not in shown]
                if missing:
                    return f"texts do not include {missing!r}; observed {shown!r}"
            else:
                present = [text for text in listed if text in shown]
                if present:
                    return f"texts include {present!r}, which must not be shown at this step"
        elif key == "marks":
            if _marks(observed.get("marks")) != _marks(expected):
                return f"marks expected {expected!r}, observed {observed.get('marks')!r}"
        elif key == "any_of":
            alternatives = cast(list[dict[str, object]], expected)
            reasons = [_mismatch(alternative, observed) for alternative in alternatives]
            if all(reason is not None for reason in reasons):
                return "no alternative matched: " + "; ".join(cast(list[str], reasons))
    return None


def _placement(fen: object) -> tuple[str, ...] | None:
    """Compare positions by piece placement and side to move only."""
    if not isinstance(fen, str):
        return None
    return tuple(fen.split()[:2])


def _marks(marks: object) -> Counter[str] | None:
    if not isinstance(marks, list):
        return None
    return Counter(json.dumps(mark, sort_keys=True) for mark in marks)


def _minor(version: str) -> str:
    return ".".join(version.split(".")[:2])


def _load_renderer(renderer_directory: Path) -> tuple[OpenLesson, Act]:
    if not renderer_directory.is_dir():
        raise RendererLoadError(f"Renderer directory does not exist: {renderer_directory}")

    renderer_module_path = renderer_directory / "renderer.py"
    if not renderer_module_path.is_file():
        raise RendererLoadError(f"Renderer adapter is missing: {renderer_module_path}")

    module = _load_module(renderer_module_path)
    open_lesson = getattr(module, "open_lesson", None)
    act = getattr(module, "act", None)
    if not callable(open_lesson) or not callable(act):
        message = (
            "A LessonSpec 1.0 renderer adapter defines open_lesson(lesson: dict) and "
            f"act(action: dict), each returning an observation: {renderer_module_path}"
        )
        if hasattr(module, "render_visualization"):
            message += " (render_visualization is the 0.x adapter and is no longer used)"
        raise RendererLoadError(message)
    return cast(OpenLesson, open_lesson), cast(Act, act)


def _load_module(renderer_module_path: Path) -> ModuleType:
    name = "spot64_conformance_renderer"
    specification = spec_from_file_location(name, renderer_module_path)
    if specification is None or specification.loader is None:
        raise RendererLoadError(f"Unable to load renderer adapter: {renderer_module_path}")

    module = module_from_spec(specification)
    # Registered first, as a normal import would, so dataclasses and typing in the
    # adapter can resolve their own module.
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module
