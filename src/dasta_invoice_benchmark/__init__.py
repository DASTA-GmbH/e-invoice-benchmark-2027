"""DASTA synthetic e-invoice benchmark, 2027 edition."""

from .compare import compare, totals_differ
from .evaluate import evaluate, predict, score
from .generate import generate

__version__ = "0.1.0"
__all__ = ["compare", "evaluate", "generate", "predict", "score", "totals_differ"]
