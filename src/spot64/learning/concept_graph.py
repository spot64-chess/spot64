"""The concept graph: chess ideas with stable IDs, prerequisites and typed links.

``concept-graph.json`` beside this module is the one source of truth; this
module types it, loads it and refuses an invalid graph. The rules for
changing it are in ``docs/concept-ontology.md``. The JSON Schema is stored
at ``schemas/concept-graph.schema.json`` (regenerate with
``uv run python -m spot64.learning.concept_graph``).

A JSON Schema checks each record on its own. The rules that span records are
checked here when the graph loads: IDs are unique, every reference resolves,
prerequisites and replacements form no loop, and every link has the number
of concepts its type allows.

Looking up an ID returns that concept as written, whatever its status. A
retired concept keeps its definition, and nothing follows its replacement
automatically: a reader that wants the replacement reads ``retirement``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

GRAPH_PATH = Path(__file__).with_name("concept-graph.json")
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "concept-graph.schema.json"
SCHEMA_ID = "https://github.com/spot64-chess/spot64/schemas/concept-graph.schema.json"

ConceptId = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$"),
    Field(
        description=(
            "Lowercase words joined by underscores, with no dots, so it can never equal "
            "a diagnosis code. Never reused and never deleted."
        )
    ),
]
AreaId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")]
Version = Annotated[
    str,
    StringConstraints(pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$"),
    Field(description="A graph version: MAJOR.MINOR.PATCH."),
]
Text = Annotated[str, StringConstraints(pattern=r"\S")]
LinkType = Literal["exact", "partial", "one_to_many"]
Replacement = Literal["renamed", "split", "merged", "none"]
Status = Literal["active", "deprecated", "retired"]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Area(_Record):
    """A group of concepts. Regrouping a concept changes its area, never its ID."""

    id: AreaId
    name: Text


class Deprecation(_Record):
    """A concept still valid and resolvable that new content should no longer choose."""

    in_version: Version = Field(description="The graph version that deprecated the concept.")
    reason: Text
    prefer: tuple[ConceptId, ...] = Field(
        default=(), description="Concepts new content should use instead; advisory."
    )


class Retirement(_Record):
    """A concept no longer used for new references. It keeps its name and definition."""

    in_version: Version = Field(description="The graph version that retired the concept.")
    reason: Text
    replacement: Replacement = Field(
        description=(
            "renamed: one concept with the same meaning; split: several concepts that "
            "together cover it; merged: one broader concept; none: nothing replaces it."
        )
    )
    replaced_by: tuple[ConceptId, ...] = Field(
        default=(), description="The replacing concepts. Readers never follow them silently."
    )

    @model_validator(mode="after")
    def _replacement_count(self) -> Retirement:
        count = len(self.replaced_by)
        if self.replacement == "split":
            allowed = count >= 2
        elif self.replacement == "none":
            allowed = count == 0
        else:
            allowed = count == 1
        if not allowed:
            raise ValueError(
                f"A {self.replacement!r} retirement cannot name {count} replacing concepts"
            )
        return self


class Concept(_Record):
    """One chess idea: what a lesson unit or a mastery row is about."""

    id: ConceptId
    name: Text
    definition: Text = Field(
        description="What the concept covers. Changing what it covers needs a new concept."
    )
    area: AreaId = Field(description="The ID of the concept's area.")
    since: Version = Field(description="The graph version that added the concept.")
    prerequisites: tuple[ConceptId, ...] = Field(
        default=(),
        description="Concepts this one cannot be defined or recognised without.",
    )
    deprecation: Deprecation | None = None
    retirement: Retirement | None = None

    @property
    def status(self) -> Status:
        if self.retirement is not None:
            return "retired"
        if self.deprecation is not None:
            return "deprecated"
        return "active"


class Link(_Record):
    """How one term of another vocabulary relates to concepts."""

    term: Text
    type: LinkType = Field(
        description=(
            "exact: the term and one concept cover the same idea with the same boundaries; "
            "partial: the term covers part of one concept, more than it, or overlaps it, "
            "as the note says; one_to_many: the term spans several concepts."
        )
    )
    concepts: tuple[ConceptId, ...]
    note: Text | None = Field(default=None, description="How a partial link differs.")

    @model_validator(mode="after")
    def _shape(self) -> Link:
        _unique(f"link {self.term!r} concept", self.concepts)
        count = len(self.concepts)
        if self.type == "one_to_many":
            if count < 2:
                raise ValueError(f"one_to_many link {self.term!r} names {count} concepts")
        elif count != 1:
            raise ValueError(f"{self.type} link {self.term!r} names {count} concepts, not one")
        if self.type == "partial" and self.note is None:
            raise ValueError(f"partial link {self.term!r} has no note saying how it differs")
        return self


class Unlinked(_Record):
    """A term that is deliberately not linked to any concept."""

    term: Text
    reason: Text


class Vocabulary(_Record):
    """Every term of one vocabulary, either linked or unlinked with a reason."""

    description: Text
    linked: tuple[Link, ...]
    unlinked: tuple[Unlinked, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        return (*(link.term for link in self.linked), *(entry.term for entry in self.unlinked))


class PracticeTheme(_Record):
    """A puzzle theme tag that also practises noticing concepts it is not about."""

    term: Text = Field(description="A linked term of puzzle_themes.")
    concepts: tuple[ConceptId, ...] = Field(min_length=1)
    note: Text = Field(description="Why solving these puzzles practises the concepts.")


class Practice(_Record):
    """What puzzles practise beyond what their tags mean.

    A diagnosis is practised by the tags about one of its concepts, and by the tags
    listed here for one of them.
    """

    themes: tuple[PracticeTheme, ...] = ()
    unpractised: tuple[Unlinked, ...] = Field(
        default=(),
        description="Diagnosis codes deliberately left without a practice theme, with a reason.",
    )


VocabularyName = Literal[
    "diagnosis_codes", "puzzle_themes", "narrator_terms", "content_skill_codes"
]


class Vocabularies(_Record):
    diagnosis_codes: Vocabulary
    puzzle_themes: Vocabulary
    narrator_terms: Vocabulary
    content_skill_codes: Vocabulary


class ConceptGraph(_Record):
    """Spot64's versioned graph of chess concepts."""

    format: Literal["concept-graph/2"] = Field(
        description="The document format. It changes only when this schema's shape does."
    )
    version: Version = Field(description="The graph's version.")
    areas: tuple[Area, ...]
    concepts: tuple[Concept, ...]
    related: tuple[tuple[ConceptId, ConceptId], ...] = Field(
        default=(),
        description=(
            "Loose two-way associations between concepts. They order nothing, and a pair "
            "is never also a prerequisite."
        ),
    )
    links: Vocabularies
    practice: Practice

    @model_validator(mode="after")
    def _references(self) -> ConceptGraph:
        _unique("area", (area.id for area in self.areas))
        _unique("concept", (concept.id for concept in self.concepts))
        concepts = {concept.id: concept for concept in self.concepts}
        areas = {area.id for area in self.areas}
        graph_version = _version(self.version)
        for concept in self.concepts:
            _check_concept(concept, concepts, areas, graph_version)
        _acyclic("prerequisite", {c.id: c.prerequisites for c in self.concepts})
        _acyclic(
            "replacement",
            {c.id: c.retirement.replaced_by for c in self.concepts if c.retirement is not None},
        )
        _check_related(self.related, concepts)
        for name, vocabulary in self.links:
            _check_vocabulary(name, vocabulary, concepts)
        _check_narrator_terms(self.links.narrator_terms, concepts)
        _check_practice(self, concepts)
        return self

    def linked_concepts(self, vocabulary: VocabularyName, term: str) -> tuple[str, ...]:
        """The concepts a term of another vocabulary links to; () for a deliberately unlinked one.

        A term the vocabulary does not list raises ``KeyError``: it is a typo or
        needs a newer graph, never an empty answer.
        """
        terms: Vocabulary = getattr(self.links, vocabulary)
        for link in terms.linked:
            if link.term == term:
                return link.concepts
        if any(entry.term == term for entry in terms.unlinked):
            return ()
        raise KeyError(f"{term!r} is not a term of {vocabulary} in concept graph {self.version}")

    def linked_terms(self, vocabulary: VocabularyName, concept_ids: Iterable[str]) -> list[str]:
        """The terms of a vocabulary that link to any of these concepts, in the graph's order."""
        wanted = set(concept_ids)
        terms: Vocabulary = getattr(self.links, vocabulary)
        return [link.term for link in terms.linked if wanted & set(link.concepts)]

    def practised_codes(self) -> dict[str, frozenset[str]]:
        """The diagnosis codes each puzzle theme tag practises, for tags that practise any."""
        extra = {entry.term: entry.concepts for entry in self.practice.themes}
        practised = {
            link.term: frozenset(
                self.linked_terms("diagnosis_codes", (*link.concepts, *extra.get(link.term, ())))
            )
            for link in self.links.puzzle_themes.linked
        }
        return {theme: codes for theme, codes in practised.items() if codes}

    def concept(self, concept_id: str) -> Concept:
        """The concept with ``concept_id`` as written, whatever its status."""
        for concept in self.concepts:
            if concept.id == concept_id:
                return concept
        raise KeyError(f"Unknown concept {concept_id!r}")


def _version(value: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in value.split("."))
    return major, minor, patch


def _unique(kind: str, ids: Iterable[str]) -> None:
    seen: set[str] = set()
    for item in ids:
        if item in seen:
            raise ValueError(f"Duplicate {kind} ID {item!r}")
        seen.add(item)


def _resolve(owner: str, field: str, ids: Iterable[str], concepts: Mapping[str, Concept]) -> None:
    for concept_id in ids:
        if concept_id not in concepts:
            raise ValueError(f"{owner} {field} names unknown concept {concept_id!r}")
        if concept_id == owner:
            raise ValueError(f"{owner} {field} names itself")


def _check_concept(
    concept: Concept,
    concepts: Mapping[str, Concept],
    areas: set[str],
    graph_version: tuple[int, int, int],
) -> None:
    if concept.area not in areas:
        raise ValueError(f"{concept.id} names unknown area {concept.area!r}")
    since = _version(concept.since)
    if since > graph_version:
        raise ValueError(f"{concept.id} was added in {concept.since}, after the graph version")
    _unique(f"{concept.id} prerequisite", concept.prerequisites)
    _resolve(concept.id, "prerequisite", concept.prerequisites, concepts)
    for lifecycle in (concept.deprecation, concept.retirement):
        if lifecycle is not None and not since <= _version(lifecycle.in_version) <= graph_version:
            raise ValueError(
                f"{concept.id} changed status in {lifecycle.in_version}, outside "
                f"{concept.since} to the graph version"
            )
    if concept.retirement is not None:
        _unique(f"{concept.id} replacement", concept.retirement.replaced_by)
        _resolve(concept.id, "replacement", concept.retirement.replaced_by, concepts)
    if concept.deprecation is not None:
        _unique(f"{concept.id} preferred concept", concept.deprecation.prefer)
        _resolve(concept.id, "preferred concept", concept.deprecation.prefer, concepts)
    if concept.status == "retired":
        return
    preferred = concept.deprecation.prefer if concept.deprecation is not None else ()
    for prerequisite in (*concept.prerequisites, *preferred):
        if concepts[prerequisite].status == "retired":
            raise ValueError(f"{concept.id} depends on or prefers retired concept {prerequisite!r}")


def _acyclic(kind: str, edges: Mapping[str, tuple[str, ...]]) -> None:
    done: set[str] = set()

    def visit(node: str, path: tuple[str, ...]) -> None:
        if node in path:
            loop = " -> ".join((*path[path.index(node) :], node))
            raise ValueError(f"The {kind}s form a loop: {loop}")
        if node in done:
            return
        for target in edges.get(node, ()):
            visit(target, (*path, node))
        done.add(node)

    for node in edges:
        visit(node, ())


def _check_related(related: tuple[tuple[str, str], ...], concepts: Mapping[str, Concept]) -> None:
    pairs: set[frozenset[str]] = set()
    for first, second in related:
        _resolve(first, "related concept", (second,), concepts)
        _resolve(second, "related concept", (first,), concepts)
        pair = frozenset((first, second))
        if pair in pairs:
            raise ValueError(f"{first} and {second} are related twice")
        pairs.add(pair)
        if first in concepts[second].prerequisites or second in concepts[first].prerequisites:
            raise ValueError(f"{first} and {second} are both related and a prerequisite")


def _check_vocabulary(name: str, vocabulary: Vocabulary, concepts: Mapping[str, Concept]) -> None:
    _unique(f"{name} term", vocabulary.terms)
    exact: dict[str, str] = {}
    for link in vocabulary.linked:
        for concept_id in link.concepts:
            if concept_id not in concepts:
                raise ValueError(f"{name} term {link.term!r} names unknown concept {concept_id!r}")
            if concepts[concept_id].status == "retired":
                raise ValueError(f"{name} term {link.term!r} names retired concept {concept_id!r}")
        if link.type == "exact":
            (concept_id,) = link.concepts
            if concept_id in exact:
                raise ValueError(
                    f"{name} terms {exact[concept_id]!r} and {link.term!r} are both exact "
                    f"links to {concept_id!r}"
                )
            exact[concept_id] = link.term


def _check_practice(graph: ConceptGraph, concepts: Mapping[str, Concept]) -> None:
    _unique("practice theme", (entry.term for entry in graph.practice.themes))
    links = {link.term: link for link in graph.links.puzzle_themes.linked}
    for entry in graph.practice.themes:
        if entry.term not in links:
            raise ValueError(f"practice theme {entry.term!r} is not a linked puzzle theme")
        _unique(f"practice theme {entry.term!r} concept", entry.concepts)
        for concept_id in entry.concepts:
            if concept_id not in concepts or concepts[concept_id].status == "retired":
                raise ValueError(
                    f"practice theme {entry.term!r} names unknown or retired concept {concept_id!r}"
                )
            if concept_id in links[entry.term].concepts:
                raise ValueError(
                    f"practice theme {entry.term!r} already links to concept {concept_id!r}"
                )
    _unique("unpractised code", (entry.term for entry in graph.practice.unpractised))
    practised = frozenset[str]().union(*graph.practised_codes().values())
    for unpractised in graph.practice.unpractised:
        if unpractised.term not in graph.links.diagnosis_codes.terms:
            raise ValueError(f"unpractised code {unpractised.term!r} is not a diagnosis code")
        if unpractised.term in practised:
            raise ValueError(f"unpractised code {unpractised.term!r} has a practice theme")


def _check_narrator_terms(vocabulary: Vocabulary, concepts: Mapping[str, Concept]) -> None:
    """A concept ID spelt like a narrator term must mean exactly what that term means."""
    links = {link.term: link for link in vocabulary.linked}
    for term in vocabulary.terms:
        if term in concepts:
            link = links.get(term)
            if link is None or link.type != "exact" or link.concepts != (term,):
                raise ValueError(
                    f"narrator term {term!r} shares a concept's ID, so it must be an exact "
                    "link to that concept"
                )


def definition_digest(concept: Concept) -> str:
    """The SHA-256 of a concept's definition, which changes when its wording does."""
    return hashlib.sha256(concept.definition.encode("utf-8")).hexdigest()


def parse_concept_graph(text: str) -> ConceptGraph:
    """Validate a concept graph document; raises ``pydantic.ValidationError``."""
    return ConceptGraph.model_validate_json(text)


@cache
def load_concept_graph() -> ConceptGraph:
    """The shipped graph. An invalid graph raises instead of loading."""
    return parse_concept_graph(GRAPH_PATH.read_text(encoding="utf-8"))


# --- Schema ---------------------------------------------------------------------------


def concept_graph_schema() -> dict[str, Any]:
    # ``related`` pairs use prefixItems, which only draft 2020-12 understands.
    schema: dict[str, Any] = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    schema.update(ConceptGraph.model_json_schema())
    schema["$id"] = SCHEMA_ID
    return schema


def write_schema(path: Path = SCHEMA_PATH) -> None:
    path.write_text(
        json.dumps(concept_graph_schema(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    write_schema()
