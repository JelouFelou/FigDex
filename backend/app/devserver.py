"""Local development / integration test entry point; no external provider calls."""

import argparse

import uvicorn

from app.main import migrate

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    migrate()
    uvicorn.run("app.main:app", host="127.0.0.1", port=args.port)
