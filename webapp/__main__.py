"""Start the web interface: python -m webapp [--port 8000] [--demo]."""

import argparse
import logging

import uvicorn

from webapp.server import create_app, default_backend


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the order assistant web interface.")
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--demo", action="store_true", help="Use the offline demo, no API key.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    backend = default_backend(force_demo=True if args.demo else None)
    print(f"Mode: {backend.mode}. Open http://{args.host}:{args.port}")
    uvicorn.run(create_app(backend), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
