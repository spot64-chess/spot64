# Concept ontology

**Specification:** graph [version 2.0.0](#versions). It changes only as [Changing a specification](../CONTRIBUTING.md#changing-a-specification) says.

The concept graph lists the chess ideas a player learns: forks, passed pawns, back-rank mates and so on. Each concept has a stable ID, a name, a definition and the concepts it builds on. The graph also records how Spot64's other names for chess ideas relate to those concepts: diagnosis codes, the imported puzzle set's theme tags, the explanation narrator's terms and the skill codes on curated content.

- The graph: [`src/spot64/learning/concept-graph.json`](../src/spot64/learning/concept-graph.json). It is the one source of truth; code and documents refer to it instead of copying it.
- The schema: [`schemas/concept-graph.schema.json`](../schemas/concept-graph.schema.json), generated from the models in `spot64.learning.concept_graph` (`uv run python -m spot64.learning.concept_graph`).
- The checks: `tests/unit/test_concept_graph.py`.

The schema checks each record on its own. The rules that span records (unique IDs, references that resolve, no loops, link shapes) are checked by `spot64.learning.concept_graph` when the graph loads, and a graph that breaks one does not load.

Lesson packs, the foundations path, suggested lessons and daily puzzles read the graph and refer to concepts by ID.

## Identity

- A concept ID is lowercase words joined by underscores, with no dots: `fork`, `back_rank_mate`, `pawn_promotion`. Diagnosis codes and content skill codes always contain a dot, so a concept ID can never be mistaken for one of them.
- A concept has its own ID even when a diagnosis code means the same thing. A diagnosis code names a mistake and can be split or renamed when a detector changes; a concept names an idea and stays put. A matching code is recorded as an `exact` link.
- The ID carries no category. The concept's area (tactics, pawns, endgame and so on) is a separate field, so a concept can be regrouped without changing its ID.
- A concept ID may be spelt like a narrator term only when the two mean exactly the same thing, and the narrator term is then an `exact` link to it.
- An ID is never reused and never deleted.
- A concept is one teachable idea: what a lesson unit or a mastery row is about. A variant of an idea (a knight fork, a mate in two) is a `partial` link to the idea, not a concept of its own.

## Versions

The graph has one version, `MAJOR.MINOR.PATCH`, and each concept records the version that added it (`since`).

| Change | Version |
|---|---|
| Add a concept, an area, a prerequisite, an association or a link; deprecate or retire a concept | Minor |
| Reword a name or definition without changing what it covers | Patch |
| Change the shape of the document (the `format` field and the schema change with it) | Major |

A concept's meaning never changes, so the content alone never needs a major version.

## Relations

- **Prerequisite.** A is a prerequisite of B when B cannot be defined or recognised without A, so B's definition uses A: a discovered check needs the discovered attack and the check. Prerequisites name concepts that exist and never form a loop. An active or deprecated concept never depends on a retired one.
- **Related.** A loose two-way association that orders nothing, such as a pin and a skewer. A pair is either related or a prerequisite, never both, and is listed once.

Whether a prerequisite stops a player from starting a lesson or only advises it is for the course format to decide; the graph only records the relation.

## Links to other vocabularies

The graph has one list per vocabulary: `diagnosis_codes`, `puzzle_themes`, `narrator_terms` and `content_skill_codes`. Each term of a vocabulary is either linked or unlinked with a reason, never both and never neither.

| Type | Meaning | Shape |
|---|---|---|
| `exact` | The term and one concept cover the same idea with the same boundaries. | One concept. Within one vocabulary, a concept has at most one exact term. |
| `partial` | The term covers part of one concept, or more than it, or overlaps it. | One concept and a note saying how they differ. |
| `one_to_many` | The term spans several concepts, each covering part of it. | Two or more different concepts. |
| unlinked | The term is not a concept, such as a tag for the game phase or the length of a solution. | A reason. |

Links point at concepts that are not retired. The links never join a theme tag to a diagnosis code: both point at concepts, so a broad tag is never read as a precise diagnosis. A link describes what a term is about; it makes no diagnosis visible to players and decides nothing about a position.

The tests check that every diagnosis code in `SEED_CODES`, every narrator term, every skill code on curated content, every theme tag in the web client's theme table (`apps/spot64-web/src/components/puzzleThemes.ts`) and every tag in the pinned puzzle sample has a decision, and that the graph names no diagnosis code, narrator term or theme tag outside those lists. A new tag in a later import has no link until the graph decides it, which claims nothing.

## Practice

Daily puzzles favour the theme tags that practise a player's weak skills. A tag practises a diagnosis when both link to the same concept. Some tags also practise noticing a concept they are not about: solving a mate in 1 means looking at every check, so it helps a player who misses checks. `practice.themes` records those relations, each with a note saying why. They are related practice only: they say nothing about what the tag means, and solving such a puzzle does not show that the mistake is gone.

`practice.unpractised` lists the diagnosis codes left without a practice tag on purpose, each with a reason. The tests check that every diagnosis shown to players is either practised by a tag or listed there.

## Diagnosis codes

The diagnosis codes the graph links to are defined in `SEED_CODES` (`src/spot64/learning/diagnosis/taxonomy/seeds.py`), one record per code. Their rules are separate from the graph's:

- A code is a top-level category and a name, joined by dots: `tactics.pin`, `tactics.fork.knight`. The categories are `board_awareness`, `calculation`, `opening`, `positional`, `tactics` and `threat_processing`. A category is not a code: no diagnosis has it as its answer.
- `parent_id` names another code or a category, never the code itself.
- `incompatible_diagnoses` names other codes that exist.
- [`schemas/taxonomy.schema.json`](../schemas/taxonomy.schema.json) is generated from the model (`uv run python scripts/generate_taxonomy_schema.py`).

`tests/unit/test_taxonomy.py` checks these references and that the schema file is current. Nothing in the app reads `parent_id` or `incompatible_diagnoses` yet.

## Lifecycle

| Status | Recorded as | Meaning |
|---|---|---|
| Active | neither field | Usable. |
| Deprecated | `deprecation`: version, reason, concepts to `prefer` | Still valid and resolvable; new content should choose a preferred concept. |
| Retired | `retirement`: version, reason, `replacement`, `replaced_by` | No new references. The concept keeps its name and definition. |

A retirement says what replaced the concept:

- `renamed`: one concept with the same meaning;
- `split`: several concepts that together cover it;
- `merged`: one broader concept;
- `none`: nothing.

Replacements name concepts that exist and never form a loop.

Looking up an ID returns that concept as written, whatever its status. Nothing follows a replacement automatically: content that names a retired concept still gets the retired definition, plus an explicit pointer to what replaced it.

`tests/fixtures/concept_graph_ids.json` records every concept ever added, with its `since` version and the SHA-256 of its definition. The tests fail when a recorded concept disappears, when its definition or `since` changes, or when a concept is added without a record. The record holds digests rather than copies, so the graph stays the one source.

## Changing the graph

1. Edit `concept-graph.json` and raise its `version` as the table above says. A new concept's `since` is the new version.
2. Add each new concept to `tests/fixtures/concept_graph_ids.json`. The failing test prints the entry to add.
3. To change what a concept covers, add a new concept and retire the old one with a replacement. Never edit a definition in place to change its meaning. A rewording that keeps the meaning updates the concept's digest in the record, and the pull request says why.
4. If the models change, regenerate the schema with `uv run python -m spot64.learning.concept_graph`.
5. Run `uv run pytest tests/unit/test_concept_graph.py`.

Who approves:

- Adding a concept, area, association, prerequisite on a new concept, or link follows the normal review.
- Changing anything already recorded (deprecating, retiring or replacing a concept, rewording a definition, changing an existing concept's prerequisites, or changing a link's type or concepts) needs approval from a maintainer other than the author. The pull request says which of these it changes.
