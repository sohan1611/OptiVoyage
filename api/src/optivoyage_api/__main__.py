"""Launch the local API server."""

import uvicorn


def main() -> None:
    """Run the API on the loopback interface at port 8000."""
    uvicorn.run("optivoyage_api.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
