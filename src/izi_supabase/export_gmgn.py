"""Explicitly gated CLI for GMGN Supabase preflight and archival export."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from .client import SupabaseConfig, SupabaseError, SupabaseRestClient
from .gmgn_export import GMGNExportError, GMGNExportSession


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only SQLCipher GMGN preflight by default. "
            "Use --upload explicitly to append to the authenticated Supabase account."
        )
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("IZI_GMGN_DB_PATH", "apps/gmgn_screener/izi_observations.sqlite3"),
        help="encrypted local GMGN SQLCipher database",
    )
    parser.add_argument("--batch-size", type=int, default=100, help="read/upload rows per batch (1–100)")
    parser.add_argument(
        "--upload",
        action="store_true",
        help="explicitly append preflighted GMGN observations to the authenticated Supabase account",
    )
    args = parser.parse_args(argv)

    try:
        passphrase = getpass.getpass("GMGN SQLCipher passphrase (hidden): ")
        with GMGNExportSession(args.db, passphrase, batch_size=args.batch_size) as exporter:
            manifest = exporter.preflight()
            print(json.dumps(manifest.as_dict(), ensure_ascii=False, sort_keys=True, indent=2))
            if not args.upload:
                print(
                    "DRY RUN ONLY: no Supabase connection and no data upload was attempted. "
                    "Review the table counts and SHA-256 digests before using --upload."
                )
                return 0

            config = SupabaseConfig.from_env(os.environ)
            client = SupabaseRestClient(config)
            result = exporter.upload(client)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
            print(
                "GMGN export completed with read-back verification. "
                "The encrypted local SQLCipher source was opened read-only and was not deleted."
            )
            return 0
    except (GMGNExportError, SupabaseError, ValueError) as exc:
        print(f"PROJECT IZI GMGN export stopped: {exc}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("PROJECT IZI GMGN export cancelled; no unverified completion was reported.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
