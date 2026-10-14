"""Main module for scienta-mtrx-unlock."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from .matrix import Matrix

from scienta_mtrx_unlock.logger import LOGGER, setup_logging


def parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments.

    Args:
        argv: Optional list of arguments (defaults to sys.argv[1:]).

    Returns:
        Parsed arguments as a Namespace object.
    """
    parser = argparse.ArgumentParser(
        prog="scienta_mtrx_unlock",
        description=(
            "Command line interface for scienta-mtrx-unlock, will parse a matrix data "
            "directory and output csv."
        ),
    )

    parser.add_argument(
        "--log",
        type=str.upper,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Set the logging level (default: INFO). Case-insensitive.",
    )

    parser.add_argument(
        "data_directory",
        type=Path,
        help="The path where matrix files are stored in",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Main entry point for the application."""
    args = parse_arguments(argv)
    setup_logging(level=args.log)

    LOGGER.debug(f"Starting application with arguments: {args}")
    LOGGER.info("Logger initialized.")

    Matrix(args.data_directory)


if __name__ == "__main__":
    main()
