"""Runs SadTalker's inference.py on today's Python / NumPy 2 / PyTorch.

SadTalker (2023) was written for NumPy 1.x and PyTorch 1.x, so before starting it we:
  1. put SadTalker's folder on the import path (it imports its own code as "src.…"),
  2. restore NumPy names that NumPy 2 removed (np.float, np.int, np.VisibleDeprecationWarning, …),
  3. make torch.load accept SadTalker's .pth.tar checkpoints (torch >= 2.6 defaults to weights_only=True).
"""
import os
import runpy
import sys
import warnings

sys.path.insert(0, os.getcwd())

import numpy as np  # noqa: E402

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

_NUMPY_COMPAT = {
    "VisibleDeprecationWarning": getattr(getattr(np, "exceptions", np), "VisibleDeprecationWarning", UserWarning),
    "ComplexWarning": getattr(getattr(np, "exceptions", np), "ComplexWarning", UserWarning),
    "float": float, "int": int, "bool": bool, "object": object, "complex": complex, "str": str,
    "float_": np.float64, "complex_": np.complex128, "string_": np.bytes_, "unicode_": np.str_,
    "NaN": np.nan, "Inf": np.inf, "infty": np.inf, "NINF": -np.inf, "PINF": np.inf,
    "product": np.prod, "cumproduct": np.cumprod, "alltrue": np.all, "sometrue": np.any,
    "asfarray": lambda a, dtype=np.float64: np.asarray(a, dtype=dtype),
}
for _name, _value in _NUMPY_COMPAT.items():
    try:
        getattr(np, _name)
    except AttributeError:
        setattr(np, _name, _value)

import torch  # noqa: E402

_load = torch.load


def _load_compat(*args, **kwargs):
    kwargs.setdefault("weights_only", False)
    return _load(*args, **kwargs)


torch.load = _load_compat
sys.argv = ["inference.py", *sys.argv[1:]]
runpy.run_path("inference.py", run_name="__main__")
