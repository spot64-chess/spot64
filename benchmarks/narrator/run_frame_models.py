"""Measure installed Ollama models on the 50 recorded narrator positions.

Run from the repository root with PYTHONPATH=. and Ollama on 11434. Use an idle
Ollama instance: the benchmark serializes models and unloads between them.
"""

import asyncio
import logging
import sys
from dataclasses import replace
from pathlib import Path

from benchmarks.narrator.run_benchmark import REPO_ROOT, ModelEntry, load_config, run


class InstalledModel(ModelEntry):
    @property
    def served_name(self) -> str:
        if self.ollama_tag is None:
            raise ValueError("An installed model needs an Ollama tag")
        return self.ollama_tag


def installed(name: str, tag: str, licence: str, params_b: float, base: str) -> InstalledModel:
    return InstalledModel(
        name=name,
        role="general",
        licence=licence,
        params_b=params_b,
        base_model=base,
        training_data="See model card",
        ollama_tag=tag,
        hf_repo=None,
        hf_revision=None,
        hf_file=None,
        sha256=None,
        base_url="http://127.0.0.1:11434",
    )


if __name__ == "__main__":
    config = load_config(REPO_ROOT / "benchmarks/narrator/narrator.toml")
    config = replace(
        config,
        config_file=Path(__file__).resolve(),
        models=(
            installed("qwen2.5-7b", "qwen2.5:7b-instruct", "Apache-2.0", 7.0, "Qwen2.5"),
            installed("gemma4-12b-mlx", "gemma4:12b-mlx", "Apache-2.0", 12.0, "Gemma 4"),
        ),
        runs_per_position=1,
        num_ctx=8192,
        num_predict=0,  # No output cap override is sent to the installed tags.
        request_overrides={"think": False},
        foreign_ollama=(),
    )
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(run(config, Path(sys.argv[1]).resolve(), config.models, limit=None))
