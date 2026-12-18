"""Run the whole check from a clean start, on macOS, Linux or Windows.

  1. demo data      : start Postgres + PuppyGraph, upload schema, compare 20 queries
  2. synthetic data : same, plus latency, plus the ontology probes
  3. build the PDF

Usage:  python run_all.py            (needs Docker running)
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def sh(*cmd, env=None):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=HERE, env=env)


def start_stack(dataset):
    # down -v deletes the old Postgres data so init.sql loads the chosen CSVs again
    sh("docker", "compose", "down", "-v")
    sh("docker", "compose", "up", "-d", env={**os.environ, "DATASET": dataset})
    wait_for_postgres()
    sh(PY, "upload_schema.py")


def wait_for_postgres():
    # The postgres image runs init.sql on a socket-only server first and only
    # then listens on TCP, so a successful TCP connection means the data is loaded.
    import time
    from common import pg_connect
    for _ in range(60):
        try:
            pg_connect().close()
            return
        except Exception:
            time.sleep(2)
    raise SystemExit("Postgres did not start")


def main():
    if not os.path.exists(os.path.join(HERE, "data", "synthetic", "nodes_part.csv")):
        sh(PY, "gen_synthetic.py")

    start_stack("demo")
    sh(PY, "run_check.py", "--dataset", "demo", "--runs", "0")

    start_stack("synthetic")
    sh(PY, "run_check.py", "--dataset", "synthetic", "--runs", "20", "--warmup", "3")
    sh(PY, "ontology_check.py")

    try:
        sh(PY, "make_pdf.py")
        print("\nDone. See results/ and PuppyGraph-differential-check.pdf")
    except subprocess.CalledProcessError:
        print("\nMeasurements done (see results/). Write report_notes.json, then run: python make_pdf.py")


if __name__ == "__main__":
    main()
