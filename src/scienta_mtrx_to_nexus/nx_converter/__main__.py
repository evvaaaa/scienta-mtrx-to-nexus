"""Convert existing Matrix scans or watch for new scans."""

import argparse
import logging
import math
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .. import __version__
from .converter import Converter


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-v", "--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("service", "convert"):
        subparser = commands.add_parser(
            command,
            help="Watch for new scans" if command == "service" else "Convert existing scans",
        )
        subparser.add_argument("in_directory", type=Path, help="Instrument Matrix directory")
        subparser.add_argument("out_directory", type=Path, help="NeXus output directory")
        subparser.add_argument("--settle-seconds", type=float, default=5.0)
        subparser.add_argument(
            "--timezone", required=True, help="Instrument timezone, e.g. Europe/Berlin"
        )
        subparser.add_argument(
            "--collection-scheme",
            required=True,
            choices=[
                "non-dispersive",
                "angular dispersive",
                "spatial dispersive",
                "momentum dispersive",
            ],
        )
        if command == "service":
            subparser.add_argument("--poll-seconds", type=float, default=2.0)
            subparser.add_argument(
                "--include-existing",
                action="store_true",
                help="Also watch headers present at startup",
            )
    args = parser.parse_args(argv)
    if not math.isfinite(args.settle_seconds) or args.settle_seconds < 0:
        parser.error("--settle-seconds must be finite and non-negative")
    if args.command == "service" and (
        not math.isfinite(args.poll_seconds) or args.poll_seconds <= 0
    ):
        parser.error("--poll-seconds must be finite and positive")
    try:
        timezone = ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        parser.error(f"Invalid IANA timezone: {args.timezone}")
    logging.basicConfig(level=logging.INFO)
    converter = Converter(
        args.in_directory,
        args.out_directory,
        args.settle_seconds,
        args.collection_scheme,
        timezone,
        ignore_existing=args.command == "service" and not args.include_existing,
    )
    if args.command == "convert":
        return 0 if converter.convert_existing() else 1
    while True:
        converter.poll()
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    sys.exit(main())
