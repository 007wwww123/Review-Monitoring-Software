"""List usable D3 demo reviewer ids from the frozen Hollenbeck snapshot.

``accounts.npz`` stores only SHA-256 fingerprints, so it cannot be reversed into
the raw reviewer ids that the single-detection form expects. This helper joins
the research feature file (raw ids and labels) with the frozen snapshot, scores
the selected accounts with the same D3 model, and prints ids that can be pasted
into ``user_id``.

The printed ids and labels are research data. Do not commit the output; the
script itself contains no dataset.

Example:

    python scripts/list_d3_demo_accounts.py /path/to/fake-review-detection \
        --fake 5 --honest 5
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

SOFTWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOFTWARE / "backend"))
from app.ml.d3 import D3Scorer  # noqa: E402


def _load_rows(research: Path, model_dir: Path):
    features_path = research / "experiments" / "precision90" / "reviewer_features_v2.npz"
    if not features_path.is_file():
        raise FileNotFoundError(f"research feature file does not exist: {features_path}")
    z = np.load(features_path, allow_pickle=True)
    val = z["split"] == "val"
    ids = z["reviewer_ids"][val].astype(str)
    labels = z["y"][val].astype(int)
    names = list(z["feature_names"])
    counts = z["X"][val, names.index("n_reviews")].astype(int)
    cold = z["X"][val, names.index("user_no_history_mean")] >= .999

    with np.load(model_dir / "accounts.npz", allow_pickle=False) as snapshot:
        index = {str(key): i for i, key in enumerate(snapshot["keys"].tolist())}
        features = snapshot["features"]
        snapshot_cold = snapshot["cold"]
        products = [json.loads(value) for value in snapshot["products"].tolist()]
    scorer = D3Scorer(model_dir)

    rows = []
    for position, user_id in enumerate(ids):
        row = index.get(sha256(user_id.encode()).hexdigest())
        if row is None:
            continue
        risk = scorer.score(
            features[row], products[row], strict_cold=bool(snapshot_cold[row])
        )
        rows.append({
            "user_id": user_id,
            "label": int(labels[position]),
            "n_reviews": int(counts[position]),
            "cold": bool(cold[position]),
            "score": float(risk.score),
            "flagged": bool(risk.flagged),
        })
    return rows


def _pick(rows, label: int, flagged: bool, count: int, *, highest: bool):
    candidates = [
        row for row in rows
        if row["label"] == label and row["flagged"] is flagged
    ]
    candidates.sort(key=lambda row: row["score"], reverse=highest)
    return candidates[:count]


def _split_count(count: int) -> tuple[int, int]:
    if count <= 1:
        return count, 0
    flagged = max(1, count - 1)
    return flagged, count - flagged


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path, help="Hollenbeck research workspace root")
    parser.add_argument(
        "--model-dir", type=Path, default=SOFTWARE / "models" / "d3",
        help="directory containing lightgbm.txt, calibration.json and accounts.npz",
    )
    parser.add_argument("--fake", type=int, default=5, help="number of fake accounts")
    parser.add_argument("--honest", type=int, default=5, help="number of honest accounts")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of TSV")
    args = parser.parse_args()
    if args.fake < 0 or args.honest < 0:
        raise SystemExit("--fake and --honest must be non-negative")

    rows = _load_rows(args.research.resolve(), args.model_dir.resolve())
    fake_flagged, fake_missed = _split_count(args.fake)
    honest_clean, honest_false_positive = _split_count(args.honest)
    selection = (
        [dict(row, group="fake_flagged") for row in _pick(rows, 1, True, fake_flagged, highest=True)]
        + [dict(row, group="fake_missed") for row in _pick(rows, 1, False, fake_missed, highest=True)]
        + [dict(row, group="honest_clean") for row in _pick(rows, 0, False, honest_clean, highest=False)]
        + [dict(row, group="honest_false_positive") for row in _pick(rows, 0, True, honest_false_positive, highest=True)]
    )
    if args.json:
        print(json.dumps(selection, ensure_ascii=False, indent=2))
        return
    print("group\tlabel\tn_reviews\tcold\tscore\tflagged\tuser_id")
    for row in selection:
        print(
            f"{row['group']}\t{'fake' if row['label'] == 1 else 'honest'}\t"
            f"{row['n_reviews']}\t{row['cold']}\t{row['score']:.6f}\t"
            f"{row['flagged']}\t{row['user_id']}"
        )


if __name__ == "__main__":
    main()
