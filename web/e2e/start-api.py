"""Run the tiny live test service with isolated temporary persistence."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn


def main() -> None:
    """Keep all service datasets, models and SQLite files outside the repository."""
    with TemporaryDirectory(prefix="ov-web-live-") as directory:
        root = Path(directory)
        os.environ.update(
            OPTIVOYAGE_PRESET="tiny",
            OPTIVOYAGE_FORECASTER="baseline",
            OPTIVOYAGE_DATABASE_URL=f"sqlite:///{(root / 'live.db').as_posix()}",
            OPTIVOYAGE_ARTIFACTS_DIR=str(root),
        )
        uvicorn.run("optivoyage_api.main:create_app", factory=True, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
