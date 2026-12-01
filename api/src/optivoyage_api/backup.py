"""Export the API database to JSON lines and restore it into an empty database.

Usage (restore drill):
    python -m optivoyage_api.backup export --database-url sqlite:///artifacts/optivoyage.db --out b.jsonl
    python -m optivoyage_api.backup restore --database-url sqlite:///restored.db --source b.jsonl

PostgreSQL deployments should also keep native ``pg_dump`` backups; this format is
portable between SQLite and PostgreSQL and is what the restore drill test exercises.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import DateTime, Engine, Uuid, func, select, text

from optivoyage_api.db.models import Base
from optivoyage_api.db.session import open_database

FORMAT = "optivoyage-backup"


def _encode(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) if isinstance(value, UUID) else value


def export_database(engine: Engine, out: Path) -> dict[str, int]:
    """Write a header with row counts, then one line per row in dependency order."""
    counts: dict[str, int] = {}
    rows: list[str] = []
    with engine.connect() as connection:
        # Keep all tables on one read snapshot while the API accepts concurrent writes.
        if engine.dialect.name == "postgresql":
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
        elif engine.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN")
        for table in Base.metadata.sorted_tables:
            result = connection.execute(select(table)).mappings().all()
            counts[table.name] = len(result)
            rows.extend(
                json.dumps(
                    {"table": table.name, "row": {k: _encode(v) for k, v in row.items()}},
                    separators=(",", ":"),
                )
                for row in result
            )
    header = json.dumps({"format": FORMAT, "version": 1, "tables": counts})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return counts


def restore_database(engine: Engine, source: Path) -> dict[str, int]:
    """Load a backup into empty tables in one transaction and verify the row counts."""
    lines = source.read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    if header.get("format") != FORMAT or header.get("version") != 1:
        raise ValueError("Not an OptiVoyage backup file")
    tables = {table.name: table for table in Base.metadata.sorted_tables}
    batches: dict[str, list[dict[str, object]]] = {name: [] for name in tables}
    for line in lines[1:]:
        record = json.loads(line)
        table = tables[record["table"]]
        row = dict(record["row"])
        for column in table.columns:
            value = row.get(column.name)
            if isinstance(column.type, DateTime) and isinstance(value, str):
                row[column.name] = datetime.fromisoformat(value)
            elif isinstance(column.type, Uuid) and isinstance(value, str):
                row[column.name] = UUID(value)
        batches[table.name].append(row)
    with engine.begin() as connection:
        for name, table in tables.items():
            if connection.execute(select(func.count()).select_from(table)).scalar_one():
                raise ValueError(f"Restore target table {name} is not empty")
        for name in tables:
            if batches[name]:
                connection.execute(tables[name].insert(), batches[name])
        counts = {
            name: int(connection.execute(select(func.count()).select_from(table)).scalar_one())
            for name, table in tables.items()
        }
        expected = {name: int(count) for name, count in header["tables"].items()}
        if {name: counts.get(name, 0) for name in expected} != expected:
            raise ValueError("Restored row counts do not match the backup header")
        if engine.dialect.name == "postgresql" and counts["audit_log"]:
            connection.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('audit_log', 'id'), max(id)) "
                    "FROM audit_log"
                )
            )
    return counts


def main() -> None:
    """Command-line entry point for export and restore."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--database-url", required=True)
    export.add_argument("--out", type=Path, required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--database-url", required=True)
    restore.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    engine = open_database(args.database_url)
    try:
        counts = (
            export_database(engine, args.out)
            if args.command == "export"
            else restore_database(engine, args.source)
        )
    finally:
        engine.dispose()
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
