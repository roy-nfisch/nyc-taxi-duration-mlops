"""Launch the taxi FastAPI service using validated dotenv/process settings."""

import argparse
from pathlib import Path

import uvicorn

from src.config import ServingSettings
from src.fastapi.app import create_app


def main() -> None:
    """Load settings once and serve one model with Uvicorn."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=Path('.env'),
                        help='Literal dotenv settings; process variables take precedence')
    args = parser.parse_args()
    try:
        settings = ServingSettings.from_environment(env_file=args.env_file)
    except ValueError as error:
        parser.error(str(error))
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == '__main__':
    main()
