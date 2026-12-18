# SPDX-License-Identifier: GPL-2.0-or-later
"""Command-line interface: ``parcelvigor <command> [options]``.

Exit codes follow the usual convention: 0 on success, 2 when the command line
itself is wrong (argparse's own behaviour), 1 when the command was valid but
failed while running.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import psycopg

from parcelvigor import __version__, pipeline, report
from parcelvigor.cadastre import flag_forest_parcels, load_parcels, refresh_management_units
from parcelvigor.config import Settings, settings_from_sources, validate_commune_code
from parcelvigor.db import apply_sql_files, connect, default_sql_directory
from parcelvigor.errors import ConfigurationError, ParcelVigorError

logger = logging.getLogger("parcelvigor")

EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_USAGE_ERROR = 2

Handler = Callable[[argparse.Namespace, Settings], int]


def _commune_code(value: str) -> str:
    try:
        return validate_commune_code(value)
    except ConfigurationError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _existing_file(value: str) -> Path:
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file not found: {value}")
    return path


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a YYYY-MM-DD date, got {value!r}") from None


def _percentage(value: str) -> float:
    number = float(value)
    if not 0 <= number <= 100:
        raise argparse.ArgumentTypeError("must be between 0 and 100")
    return number


def _share(value: str) -> float:
    share = float(value)
    if not 0 < share <= 1:
        raise argparse.ArgumentTypeError("must be greater than 0 and at most 1")
    return share


def run_init_db(args: argparse.Namespace, settings: Settings) -> int:
    """Create or upgrade the schema."""
    directory = args.sql_dir or default_sql_directory()
    with connect(settings) as conn:
        files = apply_sql_files(conn, directory, settings.db_schema)
    logger.info("Schema %s is up to date (%d scripts applied)", settings.db_schema, len(files))
    return EXIT_OK


def run_load_parcels(args: argparse.Namespace, settings: Settings) -> int:
    """Load a cadastral GeoJSON file."""
    with connect(settings) as conn:
        report = load_parcels(
            conn,
            args.file,
            args.commune,
            schema=settings.db_schema,
            batch_size=settings.batch_size,
        )
    for message in report.rejections:
        logger.warning("Rejected: %s", message)
    return EXIT_OK


def run_refresh_units(args: argparse.Namespace, settings: Settings) -> int:
    """Rebuild stale management units."""
    with connect(settings) as conn:
        refresh_management_units(conn, settings.db_schema)
    return EXIT_OK


def run_flag_forest(args: argparse.Namespace, settings: Settings) -> int:
    """Flag forest parcels from a forest layer already in the database."""
    with connect(settings) as conn:
        flag_forest_parcels(
            conn,
            settings.db_schema,
            args.table,
            geom_column=args.geom_column,
            min_share=args.min_share,
        )
    return EXIT_OK


def run_compute(args: argparse.Namespace, settings: Settings) -> int:
    """Search scenes, compute NDVI statistics and store them."""
    if args.max_cloud is not None:
        settings = settings.replace(max_cloud=args.max_cloud)
    with connect(settings) as conn:
        report = pipeline.run(conn, settings, args.start, args.end, commune_code=args.commune)
    logger.info(
        "Done: %d scenes found, %d processed, %d observations written",
        report.scenes_found,
        report.scenes_processed,
        report.observations_written,
    )
    return EXIT_OK


def run_report(args: argparse.Namespace, settings: Settings) -> int:
    """Print the parcels whose seasonal NDVI dropped the most."""
    with connect(settings) as conn:
        drops = report.vigor_drops(
            conn,
            settings.db_schema,
            args.year,
            args.threshold,
            commune_code=args.commune,
            limit=args.limit,
        )
    if args.format == "csv":
        report.write_csv(drops, sys.stdout)
    elif drops:
        sys.stdout.write(report.format_table(drops))
    message = (
        "%d parcels lost more than %g %% of their seasonal NDVI between %d and %d"
        if args.limit is None
        else "Showing the %d largest drops of more than %g %% between %d and %d"
    )
    logger.info(message, len(drops), args.threshold, args.year - 1, args.year)
    return EXIT_OK


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--env-file",
        type=_existing_file,
        help="dotenv file to read settings from (process variables take precedence)",
    )
    parser.add_argument("--schema", help="database schema (default: PV_DB_SCHEMA or parcelvigor)")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging verbosity (default: PV_LOG_LEVEL or INFO)",
    )


def _add_database_commands(commands: argparse._SubParsersAction) -> None:
    init_db = commands.add_parser("init-db", help="create or upgrade the database schema")
    init_db.add_argument("--sql-dir", type=Path, help="directory of NNN_*.sql scripts")
    init_db.set_defaults(handler=run_init_db)

    load = commands.add_parser("load-parcels", help="load an Etalab cadastre GeoJSON file")
    load.add_argument("file", type=_existing_file, help="cadastre-<commune>-parcelles.json[.gz]")
    load.add_argument("--commune", type=_commune_code, required=True, help="INSEE commune code")
    load.set_defaults(handler=run_load_parcels)

    refresh = commands.add_parser("refresh-units", help="rebuild stale management units")
    refresh.set_defaults(handler=run_refresh_units)

    forest = commands.add_parser("flag-forest", help="flag parcels covered by a forest layer")
    forest.add_argument("--table", required=True, help="forest polygons, e.g. bdforet.formation")
    forest.add_argument("--geom-column", default="geom", help="geometry column (default: geom)")
    forest.add_argument(
        "--min-share",
        type=_share,
        default=0.5,
        help="minimum covered share of the parcel area (default: 0.5)",
    )
    forest.set_defaults(handler=run_flag_forest)


def _add_compute_command(commands: argparse._SubParsersAction) -> None:
    compute = commands.add_parser("compute", help="compute NDVI statistics for a date range")
    compute.add_argument("--start", type=_iso_date, required=True, help="first date, YYYY-MM-DD")
    compute.add_argument("--end", type=_iso_date, required=True, help="last date, YYYY-MM-DD")
    compute.add_argument("--commune", type=_commune_code, help="restrict to one INSEE commune")
    compute.add_argument(
        "--max-cloud",
        type=_percentage,
        help="maximum scene cloud cover in percent (default: PV_MAX_CLOUD or 40)",
    )
    compute.set_defaults(handler=run_compute)


def _threshold(value: str) -> float:
    number = float(value)
    if not 0 < number <= 100:
        raise argparse.ArgumentTypeError("must be greater than 0 and at most 100")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _add_report_command(commands: argparse._SubParsersAction) -> None:
    report_parser = commands.add_parser(
        "report", help="list parcels whose seasonal NDVI dropped from one year to the next"
    )
    report_parser.add_argument(
        "--year", type=int, required=True, help="reference year N, compared with N-1"
    )
    report_parser.add_argument(
        "--threshold",
        type=_threshold,
        default=15.0,
        help="minimum relative drop in percent (default: 15)",
    )
    report_parser.add_argument("--commune", type=_commune_code, help="restrict to one commune")
    report_parser.add_argument("--limit", type=_positive_int, help="show the largest drops only")
    report_parser.add_argument(
        "--format", choices=["table", "csv"], default="table", help="output format"
    )
    report_parser.set_defaults(handler=run_report)


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with every sub-command.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="parcelvigor",
        description="Sentinel-2 NDVI per cadastral parcel, stored in PostGIS.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    _add_common_options(parser)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    _add_database_commands(commands)
    _add_compute_command(commands)
    _add_report_command(commands)
    return parser


class _ConsoleHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Handler installed by the CLI, recognisable so it is added only once."""


def _configure_logging(level: str) -> None:
    # Only the package logger is configured, never the root logger: when
    # main() is called from another program (or from pytest), that program's
    # own handlers stay in place.
    package_logger = logging.getLogger("parcelvigor")
    package_logger.setLevel(level)
    if not any(isinstance(h, _ConsoleHandler) for h in package_logger.handlers):
        handler = _ConsoleHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
        )
        package_logger.addHandler(handler)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``parcelvigor`` command.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv[1:]``.

    Returns:
        The process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "start", None) and args.end < args.start:
        parser.error("--end must not be before --start")
    _configure_logging(args.log_level or "INFO")
    try:
        settings = settings_from_sources(args.env_file)
        if args.schema:
            settings = settings.replace(db_schema=args.schema)
        if not args.log_level:
            _configure_logging(settings.log_level)
        handler: Handler = args.handler
        return handler(args, settings)
    except ParcelVigorError as exc:
        logger.error("%s", exc)
        return EXIT_RUNTIME_ERROR
    except psycopg.Error as exc:
        # Raised by statements whose failure depends on the user's database,
        # such as a forest table that does not exist.
        logger.error("Database error: %s", str(exc).strip())
        return EXIT_RUNTIME_ERROR
    except KeyboardInterrupt:
        logger.error("Interrupted")
        return EXIT_RUNTIME_ERROR


if __name__ == "__main__":
    sys.exit(main())
