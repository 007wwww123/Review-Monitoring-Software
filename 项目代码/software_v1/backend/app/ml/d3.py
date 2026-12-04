"""Score a reviewer from an ordered D3 feature vector and product history."""
from dataclasses import dataclass
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy.special import expit, logit

from app.ml.loader import ModelLoadError

FEATURE_COUNT = 466


@dataclass(frozen=True)
class AccountRisk:
    score: float
    threshold: float
    base_score: float
    product_logit_adjustment: float

    @property
    def flagged(self) -> bool:
        return self.score >= self.threshold


class D3Scorer:
    def __init__(self, directory: Path):
        try:
            config = json.loads((directory / "calibration.json").read_text(encoding="utf-8"))
            self.booster = lgb.Booster(model_file=str(directory / "lightgbm.txt"))
            self.threshold = float(config["threshold"])
            self.product_weight = float(config["product_logit_weight"])
            self.product_coefficients = {
                product: float(value) for product, value in config["product_coefficients"].items()
            }
            coefficients = list(self.product_coefficients.values())
            if (
                config["seed"] != 2026
                or config["scoring_unit"] != "reviewer"
                or self.booster.num_feature() != FEATURE_COUNT
                or self.threshold != 0.8204679102935399
                or self.product_weight != 0.5
                or not self.product_coefficients
                or not all(isinstance(product, str) and product for product in self.product_coefficients)
                or not np.isfinite(coefficients).all()
            ):
                raise ValueError("unexpected D3 model or calibration contract")
        except (OSError, KeyError, TypeError, ValueError, AttributeError, lgb.basic.LightGBMError) as exc:
            raise ModelLoadError(f"failed to load D3 model: {exc}") from exc

    def score(self, features: np.ndarray, products: list[str], *, strict_cold: bool) -> AccountRisk:
        features = np.asarray(features, dtype=np.float64)
        if features.shape != (FEATURE_COUNT,) or not np.isfinite(features).all():
            raise ValueError("expected 466 finite reviewer features in D3 order")
        unique_products = set(products)
        if not unique_products:
            raise ValueError("at least one reviewed product is required")
        base = float(self.booster.predict(features[np.newaxis, :], num_threads=1)[0])
        effect = (
            0.0 if strict_cold else
            self.product_weight * sum(self.product_coefficients.get(p, 0.0) for p in sorted(unique_products))
            / len(unique_products)
        )
        score = base if effect == 0.0 else float(expit(logit(base) + effect))
        return AccountRisk(score, self.threshold, base, effect)
