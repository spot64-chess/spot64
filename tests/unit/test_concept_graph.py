"""The concept graph's rules (docs/concept-ontology.md), checked on the shipped graph
and on copies of it broken one rule at a time."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from spot64.content.endgames.curated import ENDGAME_PUZZLES
from spot64.content.famous_games.curated import FAMOUS_GAMES
from spot64.content.openings.curated import OPENING_FAMILIES
from spot64.content.puzzle_practice import THEME_SKILLS
from spot64.content.tactics.curated import TACTICS_PUZZLES
from spot64.explanations.concepts import Concept as NarratorTerm
from spot64.learning.concept_graph import (
    GRAPH_PATH,
    SCHEMA_PATH,
    concept_graph_schema,
    definition_digest,
    load_concept_graph,
    parse_concept_graph,
)
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.evaluation.lichess_themes import FIXTURES as THEME_SAMPLE_DIR

ROOT = Path(__file__).resolve().parents[2]
ID_RECORD = ROOT / "tests" / "fixtures" / "concept_graph_ids.json"
CLIENT_THEME_TABLE = ROOT / "apps" / "spot64-web" / "src" / "components" / "puzzleThemes.ts"


def graph_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    return data


def concept(data: dict[str, Any], concept_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(c for c in data["concepts"] if c["id"] == concept_id)
    return found


def link(data: dict[str, Any], vocabulary: str, term: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        entry for entry in data["links"][vocabulary]["linked"] if entry["term"] == term
    )
    return found


def rejects(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        parse_concept_graph(json.dumps(data))


def retire(data: dict[str, Any], concept_id: str, **retirement: Any) -> None:
    concept(data, concept_id)["retirement"] = {
        "in_version": data["version"],
        "reason": "Test retirement.",
        "replacement": "none",
        **retirement,
    }


# --- Schema -------------------------------------------------------------------------------


def test_stored_schema_matches_the_models() -> None:
    stored = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert stored == concept_graph_schema(), (
        "schemas/concept-graph.schema.json is stale: run "
        "`uv run python -m spot64.learning.concept_graph`"
    )


def test_shipped_graph_validates() -> None:
    graph = load_concept_graph()
    assert graph.concepts


@pytest.mark.parametrize(
    ("field", "value"), [("format", "concept-graph/1"), ("version", "1.0"), ("extra", 1)]
)
def test_graph_document_shape_is_enforced(field: str, value: object) -> None:
    data = graph_data()
    data[field] = value
    rejects(data, field)


# --- Practice ------------------------------------------------------------------------------


def test_daily_puzzles_practise_the_visible_diagnoses_through_the_graph() -> None:
    assert THEME_SKILLS == {
        "hangingPiece": {"board_awareness.hanging_piece", "threat_processing.missed_capture"},
        "mateIn1": {"threat_processing.missed_check"},
        "defensiveMove": {"threat_processing.missed_direct_threat"},
        "fork": {"tactics.fork.knight"},
    }


def test_every_visible_diagnosis_has_a_practice_theme_or_a_reason_for_none() -> None:
    graph = load_concept_graph()
    practised = frozenset[str]().union(*graph.practised_codes().values())
    unpractised = {entry.term for entry in graph.practice.unpractised}
    assert practised | unpractised >= TRUSTED_CODES


@pytest.mark.parametrize(
    "change,message",
    [
        ({"term": "endgame"}, "'endgame' is not a linked puzzle theme"),
        ({"concepts": ["no_such_concept"]}, "unknown or retired concept 'no_such_concept'"),
        ({"concepts": ["checkmate"]}, "already links to concept 'checkmate'"),
        ({"concepts": []}, "concepts"),
        ({"term": "defensiveMove"}, "Duplicate practice theme ID 'defensiveMove'"),
    ],
)
def test_a_practice_theme_adds_a_known_concept_to_a_linked_tag(
    change: dict[str, Any], message: str
) -> None:
    data = graph_data()
    data["practice"]["themes"][0].update(change)
    rejects(data, message)


@pytest.mark.parametrize(
    "term,message",
    [
        ("threat_processing.missed_check", "has a practice theme"),
        ("threat_processing.typo", "is not a diagnosis code"),
    ],
)
def test_an_unpractised_code_is_a_diagnosis_without_a_practice_theme(
    term: str, message: str
) -> None:
    data = graph_data()
    data["practice"]["unpractised"][0]["term"] = term
    rejects(data, message)


# --- Identity ------------------------------------------------------------------------------


def test_concept_ids_are_unique() -> None:
    data = graph_data()
    data["concepts"].append({**concept(data, "fork"), "name": "Another fork"})
    rejects(data, "Duplicate concept ID 'fork'")


@pytest.mark.parametrize("bad_id", ["tactics.fork", "Fork", "fork_", "double-attack", ""])
def test_concept_ids_cannot_look_like_diagnosis_codes_or_vary_in_spelling(bad_id: str) -> None:
    data = graph_data()
    concept(data, "fork")["id"] = bad_id
    rejects(data, "concepts")


@pytest.mark.parametrize("definition", [None, "", "  \n"])
def test_every_concept_has_a_definition(definition: str | None) -> None:
    data = graph_data()
    if definition is None:
        del concept(data, "fork")["definition"]
    else:
        concept(data, "fork")["definition"] = definition
    rejects(data, "definition")


def test_a_concept_cannot_be_added_after_the_graph_version() -> None:
    data = graph_data()
    concept(data, "fork")["since"] = "9.0.0"
    rejects(data, "fork was added in 9.0.0, after the graph version")


def test_every_recorded_id_keeps_its_version_and_definition() -> None:
    graph = load_concept_graph()
    record = json.loads(ID_RECORD.read_text(encoding="utf-8"))["concepts"]
    for entry in record:
        current = graph.concept(entry["id"])
        assert current.since == entry["since"], entry["id"]
        assert definition_digest(current) == entry["definition_sha256"], (
            f"The definition of {entry['id']!r} changed in place. Changing what a concept "
            "covers needs a new concept (docs/concept-ontology.md)."
        )
    unrecorded = [
        {"id": c.id, "since": c.since, "definition_sha256": definition_digest(c)}
        for c in graph.concepts
        if c.id not in {entry["id"] for entry in record}
    ]
    assert not unrecorded, f"Add to {ID_RECORD.name}: {json.dumps(unrecorded)}"


# --- Prerequisites and associations ----------------------------------------------------------


def test_prerequisites_resolve() -> None:
    data = graph_data()
    concept(data, "fork")["prerequisites"] = ["double_attack", "knight_moves"]
    rejects(data, "fork prerequisite names unknown concept 'knight_moves'")


def test_a_concept_cannot_be_its_own_prerequisite() -> None:
    data = graph_data()
    concept(data, "fork")["prerequisites"] = ["fork"]
    rejects(data, "fork prerequisite names itself")


@pytest.mark.parametrize(
    "loop",
    [("piece_value", "exchange"), ("attack_and_defence", "check", "checkmate")],
)
def test_prerequisites_never_loop(loop: tuple[str, ...]) -> None:
    data = graph_data()
    # Each concept in ``loop`` already depends, directly or not, on the one before it.
    first = concept(data, loop[0])
    first["prerequisites"] = [*first.get("prerequisites", []), loop[-1]]
    rejects(data, "The prerequisites form a loop")


def test_an_active_concept_cannot_depend_on_a_retired_one() -> None:
    data = graph_data()
    retire(data, "double_attack")
    rejects(data, "fork depends on or prefers retired concept 'double_attack'")


def test_a_related_pair_is_not_also_a_prerequisite() -> None:
    data = graph_data()
    data["related"].append(["fork", "double_attack"])
    rejects(data, "fork and double_attack are both related and a prerequisite")


def test_a_related_pair_is_listed_once() -> None:
    data = graph_data()
    data["related"].append(list(reversed(data["related"][0])))
    rejects(data, "are related twice")


# --- Links ---------------------------------------------------------------------------------


def test_every_link_has_a_type() -> None:
    data = graph_data()
    del link(data, "puzzle_themes", "fork")["type"]
    rejects(data, "type")


def test_a_link_type_is_one_of_the_three() -> None:
    data = graph_data()
    link(data, "puzzle_themes", "fork")["type"] = "close"
    rejects(data, "type")


@pytest.mark.parametrize(
    ("link_type", "concepts", "message"),
    [
        ("exact", ["fork", "double_attack"], "exact link 'fork' names 2 concepts, not one"),
        ("partial", ["fork", "double_attack"], "partial link 'fork' names 2 concepts, not one"),
        ("one_to_many", ["fork"], "one_to_many link 'fork' names 1 concepts"),
        ("exact", [], "exact link 'fork' names 0 concepts, not one"),
    ],
)
def test_a_link_names_as_many_concepts_as_its_type_allows(
    link_type: str, concepts: list[str], message: str
) -> None:
    data = graph_data()
    entry = link(data, "puzzle_themes", "fork")
    entry.update(type=link_type, concepts=concepts, note="Test note.")
    rejects(data, message)


def test_a_link_names_each_concept_once() -> None:
    data = graph_data()
    link(data, "puzzle_themes", "advancedPawn")["concepts"] = ["passed_pawn", "passed_pawn"]
    rejects(data, "Duplicate link 'advancedPawn' concept ID 'passed_pawn'")


def test_a_partial_link_says_how_it_differs() -> None:
    data = graph_data()
    del link(data, "diagnosis_codes", "tactics.fork.knight")["note"]
    rejects(data, "partial link 'tactics.fork.knight' has no note")


def test_one_concept_has_at_most_one_exact_term_per_vocabulary() -> None:
    data = graph_data()
    link(data, "diagnosis_codes", "tactics.fork.knight").update(type="exact")
    data["links"]["diagnosis_codes"]["linked"].append(
        {"term": "tactics.fork.any", "type": "exact", "concepts": ["fork"]}
    )
    rejects(data, "'tactics.fork.knight' and 'tactics.fork.any' are both exact links to 'fork'")


def test_a_term_is_either_linked_or_unlinked() -> None:
    data = graph_data()
    data["links"]["puzzle_themes"]["unlinked"].append({"term": "fork", "reason": "Test."})
    rejects(data, "Duplicate puzzle_themes term ID 'fork'")


def test_links_resolve_to_concepts_in_use() -> None:
    data = graph_data()
    link(data, "puzzle_themes", "fork")["concepts"] = ["knight_fork"]
    rejects(data, "puzzle_themes term 'fork' names unknown concept 'knight_fork'")
    data = graph_data()
    retire(data, "zugzwang")
    rejects(data, "puzzle_themes term 'zugzwang' names retired concept 'zugzwang'")


def test_a_narrator_term_spelt_like_a_concept_links_exactly_to_it() -> None:
    data = graph_data()
    link(data, "narrator_terms", "fork").update(type="partial", note="Test note.")
    rejects(data, "narrator term 'fork' shares a concept's ID")


# --- Coverage of the existing vocabularies ------------------------------------------------


def content_skill_codes() -> set[str]:
    puzzles: list[dict[str, Any]] = [*TACTICS_PUZZLES, *ENDGAME_PUZZLES]
    return {
        *(code for puzzle in puzzles for code in puzzle["skill_mapping"]),
        *(code for item in OPENING_FAMILIES for code in item.skill_mapping),
        *(code for game in FAMOUS_GAMES for code in game.skill_mapping),
    }


def theme_sample_tags() -> set[str]:
    with (THEME_SAMPLE_DIR / "puzzles.csv").open(encoding="utf-8", newline="") as sample:
        return {tag for row in csv.DictReader(sample) for tag in row["Themes"].split()}


def test_every_diagnosis_code_has_a_decision_and_no_other_code_does() -> None:
    assert set(load_concept_graph().links.diagnosis_codes.terms) == set(SEED_CODES)


def test_every_narrator_term_has_a_decision_and_no_other_term_does() -> None:
    assert set(load_concept_graph().links.narrator_terms.terms) == set(get_args(NarratorTerm))


def test_every_content_skill_code_has_a_decision_and_no_other_code_does() -> None:
    assert set(load_concept_graph().links.content_skill_codes.terms) == content_skill_codes()


def client_theme_tags() -> set[str]:
    """The tag keys of the web client's theme table (its ``GROUPS``)."""
    text = CLIENT_THEME_TABLE.read_text(encoding="utf-8")
    table = text[text.index("const GROUPS") : text.index("const LABELS")]
    return set(re.findall(r"\b([A-Za-z0-9]+): '", table))


def test_every_theme_tag_the_app_names_has_a_decision_and_no_other_tag_does() -> None:
    assert set(load_concept_graph().links.puzzle_themes.terms) == client_theme_tags()


def test_every_theme_tag_in_the_puzzle_sample_has_a_decision() -> None:
    decided = set(load_concept_graph().links.puzzle_themes.terms)
    assert theme_sample_tags() - decided == set()


# --- Lifecycle ------------------------------------------------------------------------------


def test_a_retired_concept_keeps_its_meaning_and_names_its_replacement() -> None:
    data = graph_data()
    original = concept(data, "zugzwang")
    data["concepts"].append({**original, "id": "zugzwang_position"})
    retire(data, "zugzwang", replacement="renamed", replaced_by=["zugzwang_position"])
    link(data, "puzzle_themes", "zugzwang")["concepts"] = ["zugzwang_position"]

    retired = parse_concept_graph(json.dumps(data)).concept("zugzwang")
    assert retired.status == "retired"
    assert retired.definition == original["definition"]
    assert retired.retirement is not None
    assert retired.retirement.replaced_by == ("zugzwang_position",)


@pytest.mark.parametrize(
    ("retirement", "message"),
    [
        ({"reason": None}, "reason"),
        ({"replacement": None}, "replacement"),
        ({"replacement": "renamed"}, "A 'renamed' retirement cannot name 0 replacing concepts"),
        (
            {"replacement": "split", "replaced_by": ["fork"]},
            "A 'split' retirement cannot name 1 replacing concepts",
        ),
        ({"replaced_by": ["fork"]}, "A 'none' retirement cannot name 1 replacing concepts"),
        (
            {"replacement": "merged", "replaced_by": ["double_attack_plus"]},
            "zugzwang replacement names unknown concept 'double_attack_plus'",
        ),
        ({"in_version": "9.0.0"}, "zugzwang changed status in 9.0.0"),
    ],
)
def test_a_retirement_records_why_and_what_replaces_it(
    retirement: dict[str, Any], message: str
) -> None:
    data = graph_data()
    retire(data, "zugzwang", **{k: v for k, v in retirement.items() if v is not None})
    for key in [k for k, v in retirement.items() if v is None]:
        del concept(data, "zugzwang")["retirement"][key]
    data["links"]["puzzle_themes"]["linked"] = [
        e for e in data["links"]["puzzle_themes"]["linked"] if e["term"] != "zugzwang"
    ]
    rejects(data, message)


@pytest.mark.parametrize(
    ("lifecycle", "fields", "message"),
    [
        (
            "retirement",
            {"replacement": "split", "replaced_by": ["clearance", "clearance"]},
            "Duplicate zugzwang replacement ID 'clearance'",
        ),
        (
            "deprecation",
            {"prefer": ["clearance", "clearance"]},
            "Duplicate zugzwang preferred concept ID 'clearance'",
        ),
    ],
)
def test_a_lifecycle_names_each_concept_once(
    lifecycle: str, fields: dict[str, Any], message: str
) -> None:
    data = graph_data()
    if lifecycle == "retirement":
        retire(data, "zugzwang", **fields)
        themes = data["links"]["puzzle_themes"]
        themes["linked"] = [e for e in themes["linked"] if e["term"] != "zugzwang"]
    else:
        concept(data, "zugzwang")["deprecation"] = {
            "in_version": data["version"],
            "reason": "Test deprecation.",
            **fields,
        }
    rejects(data, message)


def test_replacements_never_loop() -> None:
    data = graph_data()
    retire(data, "x_ray", replacement="renamed", replaced_by=["interference"])
    retire(data, "interference", replacement="renamed", replaced_by=["x_ray"])
    themes = data["links"]["puzzle_themes"]
    themes["linked"] = [
        e for e in themes["linked"] if e["term"] not in {"xRayAttack", "interference"}
    ]
    rejects(data, "The replacements form a loop")


def test_an_unknown_concept_lookup_fails() -> None:
    with pytest.raises(KeyError, match="Unknown concept 'knight_fork'"):
        load_concept_graph().concept("knight_fork")


def test_a_term_leads_to_its_linked_concepts() -> None:
    graph = load_concept_graph()
    assert graph.linked_concepts("diagnosis_codes", "threat_processing.missed_capture") == (
        "hanging_piece",
    )
    # A term the graph deliberately leaves unlinked links to nothing, said plainly.
    assert graph.linked_concepts("puzzle_themes", "opening") == ()


def test_a_term_the_vocabulary_lacks_is_an_error_not_an_empty_answer() -> None:
    with pytest.raises(KeyError, match="'tactics.fork.queen' is not a term of diagnosis_codes"):
        load_concept_graph().linked_concepts("diagnosis_codes", "tactics.fork.queen")


def test_concepts_lead_back_to_every_term_linked_to_them() -> None:
    graph = load_concept_graph()
    assert graph.linked_terms("diagnosis_codes", ["hanging_piece"]) == [
        "board_awareness.hanging_piece",
        "threat_processing.missed_capture",
    ]
    assert graph.linked_terms("puzzle_themes", ["exchange"]) == []
