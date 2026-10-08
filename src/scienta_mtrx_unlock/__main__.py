"""Main module for scienta-mtrx-unlock.
"""

import argparse
import sys
from collections.abc import Sequence

from scienta_mtrx_unlock.logger import LOGGER, setup_logging

# Imports added here will use the configured logger


def parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments.

    Args:
        argv: Optional list of arguments (defaults to sys.argv[1:]).

    Returns:
        Parsed arguments as a Namespace object.
    """
    parser = argparse.ArgumentParser(
        prog="scienta_mtrx_unlock",
        description="Command line interface for scienta-mtrx-unlock.",
    )

    parser.add_argument(
        "--log",
        type=str.upper,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Set the logging level (default: INFO). Case-insensitive.",
    )

    # Example Argument - change or remove as needed
    parser.add_argument(
        "-n",
        "--name",
        type=str,
        default="scienta-mtrx-unlock",
        help="Name to use in the greeting (default: scienta-mtrx-unlock).",
        required=False,
    )

    # Add more arguments here as needed
    # parser.add_argument("--verbose", action="store_true", help="Enable verbose output")

    return parser.parse_args(argv)


def hello(project_name: str = "scienta-mtrx-unlock") -> str:
    """Return a greeting message.

    Returns:
        A greeting message string.
    """
    return f"Hello from {project_name}!"


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point for the application.

    Args:
        argv: Optional list of command line arguments.

    Returns:
        Exit code (0 for success, non-zero for failure).
    """
    try:
        args = parse_arguments(argv)

        # Configure logging once at the start of the application
        setup_logging(level=args.log)

        LOGGER.debug(f"Starting application with arguments: {args}")
        LOGGER.info("Logger initialized.")

        # Application logic
        message = hello(project_name=args.name)
        LOGGER.info(message)

        return 0

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
