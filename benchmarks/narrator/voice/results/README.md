# Stored voice runs

These files are the measurements of runs 1–10, made on linux-5090 on 2026-11-28. Runs 1–9 are copied from the scripts that made them. The only later edit is the project name in Ollama model names (see [PORTED.md](../../PORTED.md)). Never edit them: a new measurement goes into a new folder (guardrail 6).

| Folder | Records | Blind set, key, judgements | Judge |
|---|---|---|---|
| `run1` | `run1.jsonl` (375 comments) | none: scored by the word check only | none |
| `run2` | `run2-board.jsonl` (285) | in `run2-3-blind` | |
| `run3` | `run3-roles.jsonl` (285) | in `run2-3-blind` | |
| `run2-3-blind` | | `blind-*`: sample 0 of every cell of runs 2 and 3 (190) | session 1 |
| `run4` | `run4.jsonl` (150) | `blind4-*` (150) | session 1 |
| `run5` | `run5.jsonl` (150), `run5-12b.jsonl` (150) | `blind5-*`, `blind5b-*` (150 each) | session 1 |
| `run6` | `run6.jsonl` (100) | `blind6-*` (100) | session 1 |
| `run7` | `run7-tal.jsonl` (100) | `blind7-*` (100) | session 1 |
| `run8` | `run8-tal.jsonl` (100) | `blind8-*` (100) | session 1 |
| `run8-models` | `run8-<model>.jsonl` (11 models, 50 each), `models-vram.txt` | `blindm0-*`, `blindm1-*` (300 each), `blindm-key.json` | sessions 2 and 3, one half each |
| `run9` | `run9-<cell>.jsonl` (5 cells, 50 each) | `blind9-*` (250) | session 4 |
| `run10` | `run10-gemma.jsonl` (50 comments, gemma4-e4b Q4_K_S, with `meta`) | `blind10-*` (50) | session 5 (Claude Sonnet) |
| `vlm` | the 5 boards drawn for the vision-model test | none: the model's replies were not stored | none |

The boards in `vlm` are drawn by [python-chess](https://github.com/niklasf/python-chess) (GPL-3.0-or-later) with the piece drawings of Colin M. L. Burnett ([Cburnett](https://en.wikipedia.org/wiki/User:Cburnett), GPL-2.0-or-later).

Each folder with a blind set also holds the judge brief, word for word, as `judge-brief-<set>.md`.

Limits of these records:

- The stored H2 records came from an illegal position. In `8/1r6/8/3k4/8/8/6B1/6K1 w - - 0 1` the bishop on g2 already gives check, with White to move. This covers the 50 H2 comments of `run9` (10 per cell) and their judgements. They stay unchanged. The legal version is `H2b-skewer` in `data.py`, with the bishop on e2: the same theme, moves and facts. Run 10 uses it. Run 9 does not offer it, because run 9 must reproduce the stored records.
- Runs 1–9 predate the `meta` field. They do not record the git commit, the model digest, the Ollama version or the sampling options. The model behind each file is named in `summarise.py`. Run 9 records name the model and the options. Run 10 and new runs record all of it.
- In runs 2–9 each stored key sat in the same folder as its items file. The judges were told not to open it, and nothing stopped them. Run 10 and new sets write the key outside the judge's folder (`blind --key-out`).
- One judge session (session 1) judged the sets of runs 2–8 one after the other. Each set was blind, but the judge knew the rubric decisions it had made on the earlier sets.
- Judge session 4 ran on Claude Sonnet. Sessions 1–3 ran on the default model for subagents, and the session log does not name it. The comments themselves come from the local model of each run.
- `models-vram.txt` lacks gemma4-e4b Q3_K_M. Its 2.43 GiB is written in `summarise.py`.
