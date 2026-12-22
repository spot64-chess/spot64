"""Display names for skill codes, the one source every response uses.

A response that carries skill codes (lesson diagnoses, credited skills) also
carries ``skill_names``: a name for every code it mentions, so clients never
turn a code into words themselves.
"""

from __future__ import annotations

from collections.abc import Iterable

from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES

UNCLASSIFIED_SKILL = "Unclassified skill"

_GRAPH = load_concept_graph()
_CONTENT_NAMES = {
    link.term: " and ".join(_GRAPH.concept(idea).name for idea in link.concepts)
    for link in _GRAPH.links.content_skill_codes.linked
}


def skill_name(code: str) -> str:
    definition = SEED_CODES.get(code)
    if definition is not None:
        return definition.name
    return _CONTENT_NAMES.get(code, UNCLASSIFIED_SKILL)


def skill_names(codes: Iterable[str]) -> dict[str, str]:
    return {code: skill_name(code) for code in codes}
