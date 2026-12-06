"""Write the API description (OpenAPI schema) to frontend/src/api/openapi.json.

The frontend turns it into TypeScript types with `npm run gen:api`, so the
two halves of the app can never disagree about what the API sends.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.main import app  # noqa: E402  (needs the path set above)

out = BACKEND.parent / "frontend" / "src" / "api" / "openapi.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
print(f"Wrote {out}")
