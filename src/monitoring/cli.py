"""Run historical replay or export an Evidently report from one settings snapshot."""

import argparse
import json
from pathlib import Path

from src.config import load_replay_settings
from src.monitoring.replay import replay


def main() -> None:
    """Dispatch a monitoring command without loading reporting dependencies for replay."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name, description in (
        ('replay', 'Send historical HTTP requests and verify prediction/recording parity'),
        ('report', 'Generate Evidently quality/drift reports for the completed replay'),
    ):
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument('--env-file', type=Path, default=Path('.env'),
                             help='Literal dotenv settings; process variables take precedence')
    args = parser.parse_args()
    training, monitoring = load_replay_settings(args.env_file)
    if args.command == 'replay':
        result = replay(training, monitoring).model_dump(mode='json')
    else:
        # Evidently is needed only for reports; keep replay/help imports light.
        from src.monitoring.reporting import generate_report

        result = generate_report(training, monitoring)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
