"""Re-export of the canonical transform in backend/app/inference/preprocess.py, so training and serving
can never drift apart."""
import importlib.util
from pathlib import Path

_src = Path(__file__).resolve().parents[1] / "backend" / "app" / "inference" / "preprocess.py"
_spec = importlib.util.spec_from_file_location("dr_preprocess", _src)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
