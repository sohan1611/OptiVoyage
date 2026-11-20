"""Write the live application's public OpenAPI description without starting a server."""

import argparse
import json
from pathlib import Path

from optivoyage_api.main import app


def main() -> None:
    """Export OpenAPI to --out, defaulting to api/openapi.json."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("api/openapi.json"))
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
