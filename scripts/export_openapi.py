"""Write the backend's OpenAPI schema to frontend/src/api/openapi.json (CI fails if the committed copy is stale).

Run from the repo root: PYTHONPATH=backend backend/.venv/bin/python scripts/export_openapi.py
"""
import json
from pathlib import Path

from app.config import Settings
from app.main import create_app

out = Path(__file__).resolve().parents[1] / "frontend/src/api/openapi.json"
schema = create_app(Settings(database_url="sqlite://"), run_worker=False).openapi()
out.write_text(json.dumps(schema, indent=1) + "\n")
print(f"wrote {out}")
