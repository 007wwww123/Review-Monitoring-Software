"""Select the process-wide detector for both API and batch workers."""
import os
from pathlib import Path

from app.ml.adapter import ModelAdapter
from app.ml.loader import load_model_from_environment


def configured() -> bool:
    return bool(os.getenv("D3_DEMO_DIRECTORY")) or all(
        os.getenv(name) for name in ("MODEL_CONFIG_PATH", "MODEL_CHECKPOINT_PATH", "MODEL_MANIFEST_PATH")
    )


def load_adapter():
    if directory := os.getenv("D3_DEMO_DIRECTORY"):
        from app.ml.d3_runtime import D3DemoAdapter

        return D3DemoAdapter(Path(directory))
    return ModelAdapter(load_model_from_environment())
