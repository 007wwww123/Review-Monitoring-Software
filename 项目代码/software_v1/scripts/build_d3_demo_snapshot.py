"""Prepare D3's frozen Hollenbeck validation rows for the local demo.

The D3 model scores reviewers (accounts), not individual reviews. Its 466
features need the account's full review history, product history and co-review
graph. The application API only receives one review plus at most 30 history
items, so this script precomputes the same feature matrix and product lists used
by the research workspace and stores them in a label-free lookup snapshot.

Dependencies are the research workspace, not the application repository:
- ``<research>/experiments/precision90/reviewer_features_v2.npz``
- ``<research>/experiments/precision90/d2_graph_embeddings.npz``
- ``<research>/_download/public_reviews.zip``
- ``<research>/src/datasets/hollenbeck.py`` and the precision90 scripts

Usage (from the application repository, with the backend's Python environment):

    python scripts/build_d3_demo_snapshot.py /path/to/research /path/to/d3-deployment

The output only contains hashed reviewer ids, feature rows, the strict-cold flag
and each account's product list. Raw reviewer ids stay in the research
workspace. Copy ``lightgbm.txt`` and ``calibration.json`` from the frozen D3
deployment artifact into the same output directory before starting the backend.
"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np


def build(research: Path, output: Path, samples: int = 0):
    features_path = research / "experiments" / "precision90" / "reviewer_features_v2.npz"
    graph_path = research / "experiments" / "precision90" / "d2_graph_embeddings.npz"
    for path in (features_path, graph_path):
        if not path.is_file():
            raise FileNotFoundError(f"research artifact does not exist: {path}")

    sys.path.insert(0, str(research))
    sys.path.insert(0, str(research / "experiments" / "precision90"))
    from d3_product_timing import HERE, ZIP, open_text_stream, timing_features

    with np.load(HERE / "reviewer_features_v2.npz", allow_pickle=True) as z:
        val = z["split"] == "val"
        x, ids = z["X"][val], z["reviewer_ids"][val].astype(str)
        labels = z["y"][val].astype(int)
        names = list(z["feature_names"])
        counts = x[:, names.index("n_reviews")]
        cold = x[:, names.index("user_no_history_mean")] >= .999
    with np.load(HERE / "d2_graph_embeddings.npz", allow_pickle=True) as graph:
        lookup = {uid: i for i, uid in enumerate(graph["reviewer_ids"])}
        rows = [lookup[uid] for uid in ids]
        features = np.column_stack((x, graph["self_emb"][rows], graph["neighbor_emb"][rows],
                                    timing_features(ids, counts)))
    products = {uid: set() for uid in ids}
    with open_text_stream(ZIP) as f:
        for row in csv.DictReader(f):
            if row["reviewer_id"] in products:
                products[row["reviewer_id"]].add(row["asin"])
    assert features.shape == (7353, 466) and np.isfinite(features).all() and all(products.values())
    output.mkdir(parents=True, exist_ok=True)
    tmp = output / "accounts.partial.npz"
    np.savez_compressed(tmp, keys=[sha256(uid.encode()).hexdigest() for uid in ids],
                        features=features, cold=cold,
                        products=[json.dumps(sorted(products[uid])) for uid in ids])
    tmp.replace(output / "accounts.npz")
    print(f"Prepared {len(ids)} development validation accounts")
    if samples:
        print("Sample reviewer ids (label\tn_reviews\treviewer_id):")
        for label, name in ((1, "fake"), (0, "honest")):
            for index in np.flatnonzero(labels == label)[:samples]:
                print(f"{name}\t{int(counts[index])}\t{ids[index]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path, help="Hollenbeck research workspace root")
    parser.add_argument("output", type=Path, help="D3 demo directory for accounts.npz")
    parser.add_argument("--samples", type=int, default=0,
                        help="print N fake and N honest reviewer ids for manual demos")
    args = parser.parse_args()
    build(args.research.resolve(), args.output.resolve(), args.samples)
