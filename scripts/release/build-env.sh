#!/usr/bin/env bash
# Source from the checkout being built, before stamping or installing dependencies.
# The ordinary test matrix uses actions/setup-python; managed release builds use this patch.
export UV_PYTHON=3.12.16
export PYTHONHASHSEED=0
SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD) || return
export SOURCE_DATE_EPOCH

# Use native paths (including Windows paths) and Cargo's separator rather than splitting
# checkout or Cargo-home paths on spaces. Keep any flags the caller already supplied.
CARGO_ENCODED_RUSTFLAGS=$(uv run --no-project --python-preference only-managed python -c '
import os
from pathlib import Path

root = Path.cwd().resolve()
cargo_home = Path(os.environ.get("CARGO_HOME", str(Path.home() / ".cargo"))).resolve()
encoded = os.environ.get("CARGO_ENCODED_RUSTFLAGS")
flags = encoded.split("\x1f") if encoded else os.environ.get("RUSTFLAGS", "").split()
flags.extend([f"--remap-path-prefix={root}=/spot64", f"--remap-path-prefix={cargo_home}=/cargo"])
print("\x1f".join(flags), end="")
') || return
export CARGO_ENCODED_RUSTFLAGS

if [[ -n ${GITHUB_ENV:-} ]]; then
    printf 'UV_PYTHON=%s\nPYTHONHASHSEED=%s\nSOURCE_DATE_EPOCH=%s\nCARGO_ENCODED_RUSTFLAGS=%s\n' \
        "$UV_PYTHON" "$PYTHONHASHSEED" "$SOURCE_DATE_EPOCH" "$CARGO_ENCODED_RUSTFLAGS" >> "$GITHUB_ENV"
fi
