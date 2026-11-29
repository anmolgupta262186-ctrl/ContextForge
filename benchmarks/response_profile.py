"""Time compound retrieval and SQL memory creation on a temporary synthetic workspace."""

from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from benchmarks.run import seed
from contextforge.index import Index
from contextforge.memory import Fact, create
from contextforge.retrieval import retrieve
from contextforge.storage import Database


def median_ms(operation, repeats=9):
    times = []
    for _ in range(repeats):
        start = perf_counter()
        operation()
        times.append((perf_counter() - start) * 1000)
    return round(median(times), 3)


def run():
    with TemporaryDirectory() as path:
        database = Database(path)
        seed(database, [
            f"Asset {i:05d} was checked at station {i % 83:03d} during the afternoon inspection."
            for i in range(1000)
        ])
        index = Index(path, database)
        try:
            index.reconcile()
            query = "Where was asset 00276 checked and when was it inspected?"

            def search():
                return retrieve(database, index, "evaluation", query)

            def insert():
                with database.connect() as conn:
                    create(conn, "evaluation", Fact(content="The ceramics workshop opens at noon."))
                    conn.rollback()

            search()
            return {
                "compound_retrieval_ms": median_ms(search),
                "create_sql_ms": median_ms(insert),
            }
        finally:
            index.client.close()


if __name__ == "__main__":
    print(run())
