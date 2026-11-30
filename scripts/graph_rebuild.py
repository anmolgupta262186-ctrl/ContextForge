"""Rebuild the Neo4j projection for a single local SQLite workspace."""

import argparse
import os

from contextforge.knowledge_graph import KnowledgeGraph
from contextforge.storage import Database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    args = parser.parse_args()
    graph = KnowledgeGraph.configured(Database(os.getenv("CONTEXTFORGE_DATA", "data")))
    if graph is None:
        parser.exit(1, "Set CONTEXTFORGE_GRAPHRAG=1 before rebuilding.\n")
    try:
        count = graph.rebuild(args.workspace)
    except (KeyError, *graph.errors):
        parser.exit(
            1, "Graph rebuild failed. Check the workspace and local Neo4j connection.\n"
        )
    finally:
        graph.close()
    print(f"Rebuilt {count} source relationships.")


if __name__ == "__main__":
    main()
