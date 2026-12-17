"""One-shot CLI for syncing local public Bybit ticker snapshots to Supabase."""
from __future__ import annotations

import argparse
import os
import sys

from .client import SupabaseConfig, SupabaseError, SupabaseRestClient
from .market_sync import MarketSyncError, sync_market_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One-shot, authenticated, idempotent sync of local public Bybit market snapshots."
    )
    parser.add_argument("--db", default="data/izi-market.sqlite3", help="local collector SQLite database")
    parser.add_argument("--limit", type=int, default=100, help="most recent rows to submit (1–500)")
    args = parser.parse_args(argv)

    try:
        config = SupabaseConfig.from_env(os.environ)
        client = SupabaseRestClient(config)
        submitted = sync_market_database(args.db, client, args.limit)
    except (SupabaseError, MarketSyncError) as exc:
        print(f"PROJECT IZI Supabase sync stopped: {exc}", file=sys.stderr)
        return 1

    print(
        f"Submitted and read-back verified {submitted} market snapshots. Duplicate event keys "
        "are ignored by Supabase; this count is not a count of newly inserted rows."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
