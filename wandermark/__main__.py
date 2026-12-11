import argparse
import logging

from waitress import serve

from .wsgi import application
from .settings import MAP_ASSET_DIRS


def main():
    parser = argparse.ArgumentParser(description="Run WanderMark on this computer.")
    parser.add_argument("--host", default="127.0.0.1", help="Listening address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Listening port (default: 8000)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if not all(directory.is_dir() for directory in MAP_ASSET_DIRS.values()):
        parser.error("Map static files are missing. Rebuild the WanderMark Docker image.")
    logging.basicConfig(level=logging.INFO)
    serve(application, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
