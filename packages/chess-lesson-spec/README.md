# chess-lesson-spec

The LessonSpec lesson format used by Spot64, for anyone who wants to show Spot64 lessons on another board or in another tool.

- [SPEC.md](SPEC.md) is the specification: the lesson document, validity rules, answer handling, presentation commands, versions and conformance.
- [`schemas/lesson-spec.schema.json`](../../schemas/lesson-spec.schema.json) is the JSON schema, generated from this package's models by `scripts/generate_schemas.py`. It covers structure; SPEC.md section 3 lists the rules it cannot express, which `check_lesson` checks.
- [`src/chess_lesson_spec/fixtures/`](src/chess_lesson_spec/fixtures/) holds valid and invalid example lessons and the conformance cases.
- The Python package provides Pydantic models (`LessonSpec` and its parts), the reference validator `check_lesson`, and the `spot64-conformance` command.

The package is distributed under `GPL-3.0-or-later`, matching the repository's licence. It does not render lessons or contain Spot64 application code.

## Versions

| Package | Lesson versions it reads | Writes |
|---|---|---|
| 1.0.x | 0.1, 0.2, 1.0 | 1.0 |
| 0.2.0 | 0.1, 0.2 (any `schema_version` string was accepted) | 0.2 |

The package version follows the specification on MAJOR.MINOR: package 1.0.x implements LessonSpec 1.0, and PATCH releases fix the package without changing the specification. The compatibility rules for lessons are in SPEC.md section 7. Spot64 itself still writes 0.2.0 lessons; it will move to 1.0.0 in a later release.

## Checking lessons

```text
spot64-conformance check lesson.json
```

Prints `valid` or each problem with its reason code (SPEC.md section 9), and exits with 1 if any lesson is refused. From Python:

```python
from chess_lesson_spec import check_lesson

problems = check_lesson(document)  # [] when the lesson is valid
```

## Testing a renderer

```text
spot64-conformance run --renderer /path/to/renderer-adapter --profile board
```

The renderer directory contains `renderer.py` with `open_lesson(lesson)` and `act(action)`, each returning an observation of what the renderer shows (SPEC.md section 8). The runner opens every valid example, expects every invalid one to be refused with its reason code, and runs the scripted cases for the profile. It prints each failing case and exits with 1 if any fails. Name the profile you claim: `core` (every renderer), `board` (renderers that draw a board) or `full`.

[`examples/reference-renderer`](examples/reference-renderer/renderer.py) passes every profile. It is written from SPEC.md and the examples, and imports nothing from this package.

The 0.x adapter, `render_visualization(command)`, is no longer accepted: it could pass while drawing nothing.

## Protocol boundary

An independent client can implement the LessonSpec JSON format and a renderer adapter without copying or linking Spot64 code. That technical boundary does not determine legal obligations; assess the applicable licence and distribution model independently. This package itself is GPL-licensed.
