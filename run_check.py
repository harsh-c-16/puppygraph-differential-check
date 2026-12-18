"""Differential check: run each of the 20 queries as Cypher (PuppyGraph) and as
SQL (Postgres), compare the answers, then time both.

Usage:
  python run_check.py --dataset synthetic            # correctness + latency
  python run_check.py --dataset demo --runs 0        # correctness only

Writes to results/<dataset>/:
  correctness.csv   one row per query: row counts, match yes/no, error text
  latency.csv       one row per query: median and p95 in ms for both engines
  raw/Qxx.json      the full normalised answers from both sides (and the diff)
  machine.json      CPU / RAM / image the numbers were measured on
"""
import argparse
import csv
import json
import os
import statistics
import time

from common import (cypher_connect, machine_info, normalise, pg_connect,
                    run_cypher, run_sql)
from queries import QUERIES


def p95(samples):
    # Nearest-rank 95th percentile: with 20 samples this is the 19th smallest.
    s = sorted(samples)
    rank = max(1, -(-95 * len(s) // 100))  # ceil(0.95 * n) without importing math
    return s[rank - 1]


def timed(fn, *args):
    """Run fn and return milliseconds of wall-clock time, including fetching all rows."""
    t0 = time.perf_counter()
    fn(*args)
    return (time.perf_counter() - t0) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, help="label for the output folder, e.g. synthetic")
    ap.add_argument("--runs", type=int, default=20, help="timed runs per query and engine (0 = skip latency)")
    ap.add_argument("--warmup", type=int, default=3, help="untimed runs before timing")
    ap.add_argument("--out", default="results")
    args = ap.parse_args()

    out = os.path.join(args.out, args.dataset)
    os.makedirs(os.path.join(out, "raw"), exist_ok=True)
    pg, graph = pg_connect(), cypher_connect()

    with open(os.path.join(out, "machine.json"), "w") as f:
        json.dump({**machine_info(), "dataset": args.dataset,
                   "runs": args.runs, "warmup": args.warmup}, f, indent=2)

    # ---- 1. correctness ----------------------------------------------------
    correctness, ok_ids = [], []
    for q in QUERIES:
        row = {"id": q["id"], "question": q["question"],
               "sql_rows": "", "cypher_rows": "", "match": "", "error": ""}
        sql_res = cy_res = None
        try:
            sql_res = normalise(run_sql(pg, q["sql"]))
            row["sql_rows"] = len(sql_res)
        except Exception as e:
            row["error"] += f"SQL: {e} "
        try:
            cy_res = normalise(run_cypher(graph, q["cypher"]))
            row["cypher_rows"] = len(cy_res)
        except Exception as e:
            row["error"] += f"Cypher: {e} "

        if sql_res is None or cy_res is None:
            row["match"] = "ERROR"
        else:
            row["match"] = "yes" if sql_res == cy_res else "NO"
            if row["match"] == "yes":
                ok_ids.append(q["id"])

        # Save both answers in full, plus rows that appear on one side only.
        raw = {"id": q["id"], "question": q["question"], "cypher": q["cypher"].strip(),
               "sql": q["sql"].strip(), "sql_result": sql_res, "cypher_result": cy_res,
               "error": row["error"].strip()}
        if sql_res is not None and cy_res is not None and sql_res != cy_res:
            raw["only_in_sql"] = sorted(set(sql_res) - set(cy_res))[:50]
            raw["only_in_cypher"] = sorted(set(cy_res) - set(sql_res))[:50]
        with open(os.path.join(out, "raw", f"{q['id']}.json"), "w") as f:
            json.dump(raw, f, indent=1)

        correctness.append(row)
        print(f"{q['id']}  match={row['match']:5}  sql_rows={row['sql_rows']}  "
              f"cypher_rows={row['cypher_rows']}  {row['error'][:150]}")

    with open(os.path.join(out, "correctness.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(correctness[0]))
        w.writeheader()
        w.writerows(correctness)
    print(f"\nMATCHED {len(ok_ids)} of {len(QUERIES)}")

    # ---- 2. latency (only for queries that ran on both sides) --------------
    if args.runs <= 0:
        return
    latency = []
    for q in QUERIES:
        if next(r for r in correctness if r["id"] == q["id"])["match"] == "ERROR":
            continue
        for _ in range(args.warmup):          # warm caches / plans first
            run_sql(pg, q["sql"])
            run_cypher(graph, q["cypher"])
        # Alternate the two engines run by run so neither always goes first.
        sql_ms, cy_ms = [], []
        for _ in range(args.runs):
            sql_ms.append(timed(run_sql, pg, q["sql"]))
            cy_ms.append(timed(run_cypher, graph, q["cypher"]))
        row = {"id": q["id"],
               "sql_median_ms": round(statistics.median(sql_ms), 2),
               "sql_p95_ms": round(p95(sql_ms), 2),
               "cypher_median_ms": round(statistics.median(cy_ms), 2),
               "cypher_p95_ms": round(p95(cy_ms), 2),
               "sql_all_ms": " ".join(f"{x:.2f}" for x in sql_ms),
               "cypher_all_ms": " ".join(f"{x:.2f}" for x in cy_ms)}
        latency.append(row)
        print(f"{q['id']}  SQL median {row['sql_median_ms']:>9} ms  p95 {row['sql_p95_ms']:>9} | "
              f"Cypher median {row['cypher_median_ms']:>9} ms  p95 {row['cypher_p95_ms']:>9}")

    with open(os.path.join(out, "latency.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(latency[0]))
        w.writeheader()
        w.writerows(latency)
    graph.close()
    pg.close()


if __name__ == "__main__":
    main()
