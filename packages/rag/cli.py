"""Local incremental index command for current public source versions."""

from __future__ import annotations

import argparse
import json

from app.config import Settings
from app.db import get_engine
from packages.rag.core import Indexer, trained_embedder


def main() -> int:
    parser = argparse.ArgumentParser(description="Index ChangePulse public source versions")
    parser.add_argument("--rebuild", action="store_true", help="rebuild all derived public chunks")
    parser.add_argument(
        "--reindex-code",
        action="store_true",
        help="atomically replace chunks for current public code versions only",
    )
    arguments = parser.parse_args()
    if arguments.rebuild and arguments.reindex_code:
        parser.error("choose one reindex mode")
    settings = Settings()
    indexer = Indexer(
        get_engine(),
        trained_embedder().embed,
        settings.chunk_size_words,
        settings.chunk_overlap_words,
    )
    indexed = (
        indexer.rebuild_all()
        if arguments.rebuild
        else indexer.reindex_current_code()
        if arguments.reindex_code
        else indexer.index_pending()
    )
    print(
        json.dumps(
            {
                "indexed_versions": indexed,
                "rebuild": arguments.rebuild,
                "reindex_code": arguments.reindex_code,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
