"""D3 adapter for the frozen Hollenbeck demonstration snapshot.

D3 scores a *reviewer* (account), not a single review. The API still receives one
review plus at most 30 history items, so this demo adapter reads only ``user_id``
and looks the account up in a precomputed feature snapshot. The submitted text,
rating, product and history are persisted by the business layer but do not change
the D3 score.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import string

import numpy as np

from app.ml.adapter import AccountOutsideSnapshot, PredictionResult
from app.ml.d3 import D3Scorer, FEATURE_COUNT
from app.ml.loader import LoadedModel, ModelLoadError, _sha256

DEMO_SOURCE = "hollenbeck-seed2026-validation"
_HEX = set(string.hexdigits)
DEMO_LIMITATIONS = (
    "评分对象是 Hollenbeck 账号，不是单条评论；同一账号重复提交会得到相同评分。",
    "评分使用冻结的验证集特征快照，不读取本次提交的文本、评分或行为历史。",
    "风险分数用于排序和阈值判定，阈值来自训练折外 precision≥90% 的工作点。",
    "待复核账号需要人工审核，检测结果不替代人工事实认定。",
)


@dataclass(frozen=True)
class DemoConfig:
    scoring_unit: str = "reviewer"
    source: str = DEMO_SOURCE


class D3DemoAdapter:
    demo_mode = True

    def __init__(self, directory: Path):
        self.source = DEMO_SOURCE
        self.scorer = D3Scorer(directory)
        model_file = directory / "lightgbm.txt"
        snapshot = directory / "accounts.npz"
        try:
            with np.load(snapshot, allow_pickle=False) as data:
                keys, self.features, self.cold, products = (
                    data[key] for key in ("keys", "features", "cold", "products")
                )
            key_values = [str(key) for key in keys.tolist()]
            self.index = {key: i for i, key in enumerate(key_values)}
            self.products = [json.loads(row) for row in products.tolist()]
            if (
                len(self.index) != len(key_values)
                or not key_values
                or any(len(key) != 64 or not set(key) <= _HEX for key in key_values)
                or self.features.shape != (len(key_values), FEATURE_COUNT)
                or self.cold.shape != (len(key_values),)
                or self.cold.dtype != bool
                or not np.isfinite(self.features).all()
                or len(self.products) != len(key_values)
                or any(
                    not isinstance(product_list, list)
                    or not product_list
                    or not all(isinstance(product, str) and product for product in product_list)
                    for product_list in self.products
                )
            ):
                raise ValueError("unexpected D3 feature snapshot")
            hashes = {
                path.name: _sha256(path)
                for path in (model_file, directory / "calibration.json", snapshot)
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ModelLoadError(f"failed to load D3 demo snapshot: {exc}") from exc
        fingerprint = sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        self.loaded_model = LoadedModel(
            model=self.scorer,
            tokenizer=None,
            config=DemoConfig(),
            device="cpu",
            checkpoint_path=model_file,
            checkpoint_sha256=fingerprint,
            model_version=f"d3-hollenbeck-{fingerprint[:12]}",
            manifest={
                "model": {"name": "D3 reviewer risk"},
                "tokenizer": {"name": "not_applicable"},
                "dataset": {
                    "name": "Hollenbeck",
                    "split": "validation",
                    "seed": 2026,
                    "hashes": hashes,
                },
                "metrics": {},
            },
        )

    def contains(self, user_id: str) -> bool:
        """Return whether the exact reviewer id is present in the frozen snapshot."""
        return sha256(user_id.encode("utf-8")).hexdigest() in self.index

    def predict(self, request) -> PredictionResult:
        user_id = str(getattr(request, "user_id", ""))
        row = self.index.get(sha256(user_id.encode("utf-8")).hexdigest())
        if row is None:
            raise AccountOutsideSnapshot(
                "该账号不在 Hollenbeck 演示快照中，无法提供 D3 评分"
            )
        risk = self.scorer.score(
            self.features[row],
            self.products[row],
            strict_cold=bool(self.cold[row]),
        )
        return PredictionResult(
            authenticity="fake" if risk.flagged else "real",
            authenticity_scores={"real": 1 - risk.score, "fake": risk.score},
            threshold=risk.threshold,
            confidence=risk.score if risk.flagged else 1 - risk.score,
            semantic_authenticity_scores={"real": 0.0, "fake": 0.0},
            semantic_scores=dict.fromkeys(
                ("real", "misleading", "exaggerated", "advertising"), 0.0
            ),
            semantic_type="uncertain",
            behavior_scores=dict.fromkeys(
                (
                    "normal",
                    "review_manipulation",
                    "crowdturfing",
                    "bot_like",
                    "insufficient_evidence",
                ),
                0.0,
            ),
            behavior_normality_scores={"normal": 0.0, "abnormal": 0.0},
            behavior_type="insufficient_evidence",
            behavior_available=False,
            # D3 uses the account's precomputed history; this field describes the
            # per-request GRU history contract, which does not apply to the demo.
            history_length=0,
            semantic_weight=0.0,
            behavior_weight=0.0,
            weight_summary="D3 账号级评分；不适用语义/行为门控",
            risk_source="uncertain",
            action="review" if risk.flagged else "keep",
            route="account_risk",
            reason="hollenbeck_account_snapshot",
            limitations=DEMO_LIMITATIONS,
            account_risk={
                "score": risk.score,
                "threshold": risk.threshold,
                "flagged": risk.flagged,
                "base_score": risk.base_score,
                "product_logit_adjustment": risk.product_logit_adjustment,
                "source": self.source,
            },
        )
