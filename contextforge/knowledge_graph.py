"""Disposable, workspace-scoped Neo4j projection of SQLite memories."""

import os
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from .graph_rules import assertion

BATCH = 64
FANOUT = 6
MAX_PATHS = 8
SCHEMA = (
    """CREATE CONSTRAINT cf_entity_identity IF NOT EXISTS
       FOR (n:CFEntity) REQUIRE (n.scope,n.key) IS UNIQUE""",
    """CREATE INDEX cf_relationship_memory IF NOT EXISTS
       FOR ()-[r:CFRelation]-() ON (r.scope,r.memory)""",
)
REMOVE = """
UNWIND $ids AS memory
MATCH (a:CFEntity)-[r:CFRelation {scope:$scope,memory:memory}]->(b:CFEntity)
WHERE a.scope=$scope AND b.scope=$scope
DELETE r
RETURN collect(DISTINCT a.key) + collect(DISTINCT b.key) AS keys
"""
INSERT = """
UNWIND $facts AS fact
MERGE (a:CFEntity {scope:$scope,key:fact.left})
MERGE (b:CFEntity {scope:$scope,key:fact.right})
CREATE (a)-[:CFRelation {
    scope:$scope, memory:fact.memory, version:fact.version, kind:fact.kind,
    source:fact.source, current:fact.current, start:fact.start, end:fact.end
}]->(b)
"""
PRUNE = """
UNWIND $keys AS key
WITH DISTINCT key
MATCH (n:CFEntity {scope:$scope,key:key})
WHERE NOT EXISTS { MATCH (n)--() }
DELETE n
"""
CLEAR = "MATCH (n:CFEntity {scope:$scope}) DETACH DELETE n"
# Only these static patterns are selected by direction. All data is passed as parameters.
EXPAND = {
    forward: """
    UNWIND $seeds AS seed
    CALL (seed) {
        MATCH (a:CFEntity {scope:$scope,key:seed})
        MATCH """
    + pattern
    + """
        WHERE r.scope=$scope AND r.kind=$kind AND b.scope=$scope
          AND ($excluded IS NULL OR r.source IS NULL OR r.source <> $excluded)
          AND (($current AND r.current AND (r.start IS NULL OR r.start <= $clock)
                         AND (r.end IS NULL OR r.end > $clock))
               OR (NOT $current AND r.start < $end AND (r.end IS NULL OR $start IS NULL OR r.end > $start)))
        RETURN b.key AS target, r.memory AS memory, r.version AS version, r.source AS source
        ORDER BY target,memory LIMIT $fanout
    }
    RETURN seed,target,memory,version,source
    ORDER BY seed,target,memory
    """
    for forward, pattern in (
        (True, "(a)-[r:CFRelation]->(b:CFEntity)"),
        (False, "(a)<-[r:CFRelation]-(b:CFEntity)"),
    )
}


@dataclass(frozen=True)
class Edge:
    source_key: str
    target_key: str
    relation: str
    forward: bool
    memory: str
    version: int
    source: str | None

    def trace(self):
        left, right = (
            (self.source_key, self.target_key)
            if self.forward
            else (self.target_key, self.source_key)
        )
        return {
            "from": left,
            "to": right,
            "relation": self.relation,
            "forward": self.forward,
            "memory_id": self.memory,
            "version": self.version,
            "source_message_id": self.source,
        }


class KnowledgeGraph:
    def __init__(self, database, uri, password, *, timeout=0.75):
        from neo4j import GraphDatabase
        from neo4j.exceptions import DriverError, Neo4jError

        address = urlsplit(uri)
        if (
            address.scheme != "bolt"
            or address.hostname not in {"localhost", "127.0.0.1", "::1"}
            or address.username is not None
            or address.password is not None
            or address.path
            or address.query
            or address.fragment
        ):
            raise ValueError("Graph URI must be a loopback Bolt address")
        self.database = database
        self.timeout = timeout
        self.cooldown = 0
        self.errors = (DriverError, Neo4jError, OSError)
        self.driver = GraphDatabase.driver(
            uri,
            auth=("neo4j", password),
            connection_timeout=timeout,
            connection_acquisition_timeout=timeout,
            max_connection_pool_size=2,
            max_transaction_retry_time=0,
            notifications_min_severity="OFF",
        )
        self.ready = False
        with self.database.connect() as db:
            self.namespace = db.execute("SELECT namespace FROM graph_store").fetchone()[
                0
            ]

    @classmethod
    def configured(cls, database):
        if os.getenv("CONTEXTFORGE_GRAPHRAG", "0") != "1":
            return None
        password = os.getenv("CONTEXTFORGE_NEO4J_PASSWORD")
        if not password:
            raise ValueError("Set CONTEXTFORGE_NEO4J_PASSWORD to enable GraphRAG")
        return cls(
            database,
            os.getenv("CONTEXTFORGE_NEO4J_URI", "bolt://127.0.0.1:17687"),
            password,
        )

    def close(self):
        self.driver.close()

    def scope(self, workspace):
        return f"{self.namespace}:{workspace}"

    def ensure_schema(self):
        if self.ready:
            return
        from neo4j import Query

        with self.driver.session(database="neo4j") as session:
            for statement in SCHEMA:
                session.run(Query(statement, timeout=5)).consume()
        self.ready = True

    @staticmethod
    def write(tx, scope, rows, *, replace):
        facts = []
        for row in rows:
            edge = assertion(row) if row["id"] else None
            if edge:
                facts.append(
                    {
                        "left": edge.left,
                        "right": edge.right,
                        "kind": edge.relation,
                        "memory": row["id"],
                        "version": row["version"],
                        "source": row["source"],
                        "current": row["status"] == "active",
                        "start": row["valid_from"],
                        "end": row["valid_until"],
                    }
                )
        keys = []
        if replace:
            keys = tx.run(
                REMOVE, scope=scope, ids=[row["memory"] for row in rows]
            ).single()["keys"]
        if facts:
            tx.run(INSERT, scope=scope, facts=facts).consume()
        if keys:
            tx.run(PRUNE, scope=scope, keys=keys).consume()
        return len(facts)

    def reconcile(self, workspace, *, priority=None):
        """Apply a bounded pending batch. A crash after Bolt commit simply replays it."""
        if monotonic() < self.cooldown:
            return False
        try:
            with self.database.connect() as db:
                # Serialize authoritative changes and projection writers through the SQLite commit.
                db.execute("BEGIN IMMEDIATE")
                rows = db.execute(
                    """SELECT j.memory,m.* FROM graph_jobs j LEFT JOIN memories m
                       ON m.workspace=j.workspace AND m.id=j.memory
                       WHERE j.workspace=? ORDER BY (j.memory IS ?) DESC,j.rowid LIMIT ?""",
                    (workspace, priority, BATCH),
                ).fetchall()
                if not rows:
                    return True
                self.ensure_schema()
                db.execute("UPDATE graph_store SET used=1")
                with (
                    self.driver.session(database="neo4j") as session,
                    session.begin_transaction(timeout=self.timeout) as tx,
                ):
                    self.write(tx, self.scope(workspace), rows, replace=True)
                    tx.commit()
                db.executemany(
                    "DELETE FROM graph_jobs WHERE workspace=? AND memory=?",
                    [(workspace, row["memory"]) for row in rows],
                )
        except self.errors:
            self.cooldown = monotonic() + 5
            return False
        return True

    def rebuild(self, workspace):
        """Atomically replace this workspace's projection. An interrupted transaction rolls back."""
        with self.database.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM workspaces WHERE id=?", (workspace,)
            ).fetchone():
                raise KeyError("Unknown workspace")
            self.ensure_schema()
            db.execute("UPDATE graph_store SET used=1")
            with (
                self.driver.session(database="neo4j") as session,
                session.begin_transaction(timeout=60) as tx,
            ):
                scope = self.scope(workspace)
                tx.run(CLEAR, scope=scope).consume()
                rows = db.execute(
                    "SELECT * FROM memories WHERE workspace=? ORDER BY id", (workspace,)
                )
                count = 0
                while batch := rows.fetchmany(BATCH):
                    count += self.write(tx, scope, batch, replace=False)
                tx.commit()
            db.execute("DELETE FROM graph_jobs WHERE workspace=?", (workspace,))
        self.cooldown = 0
        return count

    def paths(self, workspace, route, period, clock, excluded):
        if monotonic() < self.cooldown:
            return None
        current = period.mode == "current"
        end = min(period.end or clock, clock)
        if period.start and period.start >= end:
            return []
        paths = [()]
        try:
            with (
                self.driver.session(
                    database="neo4j", default_access_mode="READ"
                ) as session,
                session.begin_transaction(timeout=self.timeout) as tx,
            ):
                for relation, forward in route.steps:
                    seeds = {
                        path[-1].target_key if path else route.anchor for path in paths
                    }
                    adjacent = {seed: [] for seed in seeds}
                    for hit in tx.run(
                        EXPAND[forward],
                        seeds=sorted(seeds),
                        scope=self.scope(workspace),
                        kind=relation,
                        current=current,
                        clock=clock,
                        start=period.start,
                        end=end,
                        excluded=excluded,
                        fanout=FANOUT,
                    ):
                        adjacent[hit["seed"]].append(
                            Edge(
                                hit["seed"],
                                hit["target"],
                                relation,
                                forward,
                                hit["memory"],
                                hit["version"],
                                hit["source"],
                            )
                        )
                    paths = [
                        (*path, edge)
                        for path in paths
                        for edge in adjacent[
                            path[-1].target_key if path else route.anchor
                        ]
                        if edge.target_key not in {e.source_key for e in path}
                    ][:MAX_PATHS]
                    if not paths:
                        break
        except self.errors:
            self.cooldown = monotonic() + 5
            return None
        return paths


def status(db, workspace):
    return db.execute(
        """SELECT used, (SELECT count(*) FROM graph_jobs WHERE workspace=?) AS pending
           FROM graph_store""",
        (workspace,),
    ).fetchone()
