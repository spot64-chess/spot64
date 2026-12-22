"""Replay the reviewed fit on the original 13 factors and signed scores.

Run with Python 3.12 or later. Pass the factor-clusters-v1 directory.
Use --refit --model OUTPUT to rebuild the parameters and verify them before writing.
The saved export used Python 3.12.13, numpy 2.4.4, pandas 3.0.2, sklearn 1.8.0 and
one BLAS thread. Small floating-point differences are possible with other builds.
"""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any

MODEL = Path(__file__).resolve().parents[2] / "src/spot64/explanations/reviewed-fit.json"
REVIEWED_BOARDS_SHA256 = "9f067790efbeb405d55a5412eebdc1188743a552208d473da826c6e02d154645"
TERMS = (
    "Material",
    "Imbalance",
    "Pawns",
    "Knights",
    "Bishops",
    "Rooks",
    "Queens",
    "Mobility",
    "King safety",
    "Threats",
    "Passed",
    "Space",
    "Initiative",
)


def refit(parents_path: Path, assignments_path: Path) -> dict[str, Any]:
    # Only --refit needs these; they are not project dependencies.
    import numpy as np  # type: ignore[import-not-found]
    import pandas as pd  # type: ignore[import-untyped]
    from sklearn.mixture import GaussianMixture  # type: ignore[import-not-found]

    parents = pd.read_csv(parents_path)
    train = parents[parents.partition == "train"]
    centers = train.groupby("group")[list(TERMS)].mean().to_numpy()
    data = pd.read_csv(assignments_path)
    values = np.ascontiguousarray(data[list(TERMS)])
    best_bic = math.inf
    best = None
    for seed in (64, 148):
        model = GaussianMixture(n_components=56, reg_covar=0.0001, max_iter=250, random_state=seed)
        model.fit(values)
        bic = model.bic(values)
        if model.converged_ and bic < best_bic:
            best, best_bic = model, bic
    if best is None:
        raise ValueError("Neither original fit converged")
    components = []
    for weight, mean, precision in zip(
        best.weights_, best.means_, best.precisions_cholesky_, strict=True
    ):
        components.append(
            {
                "mean": mean.tolist(),
                "precision": precision.T.tolist(),
                "bias": float(np.log(weight) + np.log(precision.diagonal()).sum()),
            }
        )
    return {
        "terms": list(TERMS),
        "parent_centers": centers.tolist(),
        "parent": 2,
        "components": components,
    }


def component_number(values: list[float], components: list[dict[str, Any]]) -> int:
    scores = []
    for component in components:
        delta = [a - b for a, b in zip(values, component["mean"], strict=True)]
        distance = sum(math.sumprod(delta, row) ** 2 for row in component["precision"])
        scores.append(component["bias"] - distance / 2)
    return scores.index(max(scores))


def read_index(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="") as source:
        rows: dict[str, dict[str, str]] = {}
        for row in csv.DictReader(source):
            key = row["position_id"]
            if key in rows:
                raise ValueError(f"Repeated position {key} in {path}")
            rows[key] = row
        return rows


def verify_boards(assignments: dict[str, dict[str, str]]) -> None:
    digest = hashlib.sha256()
    for key in sorted(assignments, key=int):
        digest.update(f"{key} {assignments[key]['fen']}\n".encode())
    if digest.hexdigest() != REVIEWED_BOARDS_SHA256:
        raise ValueError("Position IDs or boards differ from the original review")


def replay(
    model: dict[str, Any],
    parents: dict[str, dict[str, str]],
    assignments: dict[str, dict[str, str]],
    raw: dict[str, dict[str, str]],
) -> int:
    """The number of positions whose group differs from the reviewed one."""
    if list(TERMS) != model["terms"] or len(model["components"]) != 56:
        raise ValueError("Expected the reviewed 13 factors and 56 components")
    expected_ids = {key for key, row in parents.items() if int(row["group"]) == model["parent"]}
    if expected_ids != assignments.keys() or len(assignments) != 29_885:
        missing = sorted(expected_ids - assignments.keys())
        extra = sorted(assignments.keys() - expected_ids)
        raise ValueError(f"Expected 29,885 reviewed positions. Missing {missing}, extra {extra}")
    verify_boards(assignments)
    differences = 0
    for key, row in parents.items():
        if raw[key]["fen"] != row["fen"] or (
            key in assignments and assignments[key]["fen"] != row["fen"]
        ):
            raise ValueError(f"Inconsistent board for position {key}")
        score = float(row["score"])  # Pawns, from White's point of view.
        if not math.isfinite(score) or abs(score) < 0.5:
            raise ValueError(f"Unexpected signed score for position {key}: {score}")
        values = [float(raw[key][term]) / score for term in TERMS]
        distances = [math.dist(values, center) for center in model["parent_centers"]]
        parent = distances.index(min(distances))
        if parent != int(row["group"]):
            print(f"Position {key}: parent {parent}, expected {row['group']}")
            differences += 1
        if key in assignments:
            actual = component_number(values, model["components"])
            expected = int(assignments[key]["component"])
            if actual != expected:
                print(f"Position {key}: group {actual}, expected {expected}")
                differences += 1
    print(
        f"{len(parents):,} parent assignments, {len(assignments):,} reviewed assignments, "
        f"{differences:,} differences"
    )
    return differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factor_clusters", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--refit", action="store_true")
    args = parser.parse_args()
    if args.refit and args.model is None:
        parser.error("--refit requires an explicit output path with --model")
    half = args.factor_clusters / "signed-score-patterns/half-pawn"
    parents = half / "clustered-positions.csv"
    assignments = half / "big-cluster/four-tests/explore-56/assignments.csv"
    model = (
        refit(parents, assignments) if args.refit else json.loads((args.model or MODEL).read_text())
    )
    differences = replay(
        model,
        read_index(parents),
        read_index(assignments),
        read_index(args.factor_clusters / "positions.csv"),
    )
    if differences:
        raise SystemExit(1)
    if args.refit:
        args.model.write_text(json.dumps(model, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
