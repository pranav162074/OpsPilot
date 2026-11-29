"""Maintenance commands.

uv run python -m opspilot.cli reindex          # documents not embedded by the current model
uv run python -m opspilot.cli reindex --all    # every document
uv run python -m opspilot.cli dashboards       # regenerate the Grafana dashboard JSON
uv run python -m opspilot.cli dashboards --check   # fail if it's out of date (CI)
"""

import argparse
import asyncio
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from opspilot.config import get_settings
from opspilot.embeddings import build_embedder
from opspilot.ingestion.service import mark_for_reindex
from opspilot.observability import dashboards
from opspilot.worker import enqueue_ingestion


async def reindex(everything: bool) -> int:
    settings = get_settings()
    embedder = build_embedder(settings)
    await embedder.aclose()
    engine = create_async_engine(settings.database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            ids = await mark_for_reindex(session, embedder.model, everything)
    finally:
        await engine.dispose()
    for document_id in ids:
        enqueue_ingestion(document_id)
    return len(ids)


def write_dashboards(check: bool) -> int:
    rendered = dashboards.render()
    path = dashboards.DASHBOARD_PATH
    current = path.read_text(encoding="utf-8") if path.exists() else None
    if check:
        if current != rendered:
            print(f"{path} is out of date: run `uv run python -m opspilot.cli dashboards`")
            return 1
        print("Dashboard is up to date")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n": the same bytes on Windows, so --check agrees with CI
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write(rendered)
    print(f"Wrote {path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="opspilot")
    commands = parser.add_subparsers(dest="command", required=True)
    reindex_cmd = commands.add_parser("reindex", help="Queue documents to be indexed again")
    reindex_cmd.add_argument("--all", action="store_true", help="Every document, not just stale")
    dash_cmd = commands.add_parser("dashboards", help="Write the Grafana dashboard JSON")
    dash_cmd.add_argument(
        "--check", action="store_true", help="Only check the committed JSON is up to date"
    )
    args = parser.parse_args()

    if args.command == "dashboards":
        sys.exit(write_dashboards(check=args.check))

    if args.command == "reindex":
        count = asyncio.run(reindex(args.all))
        print(f"Queued {count} documents for re-indexing (the worker must be running)")


if __name__ == "__main__":
    main()
