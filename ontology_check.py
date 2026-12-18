"""Send deliberately wrong Cypher queries to PuppyGraph and record exactly what
comes back (error text or rows). For contrast, run one SQL join on Postgres that
is valid SQL but means nothing.

Usage:  python ontology_check.py        (writes results/ontology.json)
"""
import json
import os

from common import cypher_connect, pg_connect, run_sql

PROBES = [
    ("unknown vertex label",
     "MATCH (v:Vendor) RETURN count(v)"),
    ("unknown relationship type",
     "MATCH (p:Part)-[:supplied_from]->(s:Supplier) RETURN count(*)"),
    ("wrong edge direction (schema says Part -> Supplier)",
     "MATCH (s:Supplier)-[:is_supplied_by]->(p:Part) RETURN count(*)"),
    ("unknown property in RETURN",
     "MATCH (p:Part) RETURN p.cost LIMIT 1"),
    ("unknown property in WHERE",
     "MATCH (p:Part) WHERE p.cost > 100 RETURN count(p)"),
    ("real relationship between wrong labels (CarModel is never supplied)",
     "MATCH (m:CarModel)-[:is_supplied_by]->(s:Supplier) RETURN count(*)"),
]

# Valid SQL, both columns are integers, Postgres runs it happily, and the answer
# is nonsense: it pairs car models with parts whose price equals the model number.
MEANINGLESS_SQL = """
    SELECT count(*) FROM nodes_car_model m
    JOIN nodes_part p ON p.price = m.number"""


def run_with_warnings(driver, cypher):
    """Run a query and return (rows, warnings). PuppyGraph does not reject these
    queries; it answers them and attaches GQL status notifications (warnings) to
    the result summary, so we must read the summary as well as the rows."""
    with driver.session() as session:
        result = session.run(cypher)
        rows = [list(r) for r in result.values()]
        summary = result.consume()
    warnings = [{"gql_status": g.gql_status, "description": g.status_description}
                for g in summary.gql_status_objects if g.is_notification]
    return rows, warnings


def main():
    graph, pg = cypher_connect(), pg_connect()
    results = []
    for what, cypher in PROBES:
        entry = {"probe": what, "cypher": cypher}
        try:
            entry["outcome"] = "returned rows"
            entry["rows"], entry["warnings"] = run_with_warnings(graph, cypher)
        except Exception as e:
            entry["outcome"] = "error"
            entry["error_type"] = type(e).__name__
            # Neo4j driver errors carry a code and message from the server.
            entry["error_code"] = getattr(e, "code", None)
            entry["error_message"] = getattr(e, "message", None) or str(e)
        results.append(entry)
        print(json.dumps(entry, default=str)[:400])

    sql_rows = run_sql(pg, MEANINGLESS_SQL)
    contrast = {"sql": MEANINGLESS_SQL.strip(), "rows": sql_rows,
                "note": "Accepted by Postgres without any warning."}
    print("meaningless SQL join ->", sql_rows)

    os.makedirs("results", exist_ok=True)
    with open(os.path.join("results", "ontology.json"), "w") as f:
        json.dump({"probes": results, "sql_contrast": contrast}, f, indent=2, default=str)
    graph.close()
    pg.close()


if __name__ == "__main__":
    main()
