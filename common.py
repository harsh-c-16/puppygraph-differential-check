"""Connections and result normalisation shared by the scripts."""
import os
import platform
import subprocess
from decimal import Decimal

import psycopg
from neo4j import GraphDatabase

# Defaults match docker-compose.yaml. Override with environment variables if needed.
PG_DSN = os.environ.get(
    "PG_DSN", "host=localhost port=5432 dbname=supply_chain_db user=admin password=password")
CYPHER_URI = os.environ.get("CYPHER_URI", "bolt://localhost:7687")
CYPHER_USER = os.environ.get("CYPHER_USER", "puppygraph")
CYPHER_PASSWORD = os.environ.get("CYPHER_PASSWORD", "puppygraph123")


def pg_connect():
    # autocommit so every query runs on its own, outside a long transaction
    return psycopg.connect(PG_DSN, autocommit=True)


def cypher_connect():
    # PuppyGraph speaks the Bolt protocol on port 7687, so the standard
    # Neo4j Python driver works as a client.
    return GraphDatabase.driver(CYPHER_URI, auth=(CYPHER_USER, CYPHER_PASSWORD))


def run_sql(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return [list(r) for r in cur.fetchall()]


def run_cypher(driver, cypher):
    with driver.session() as session:
        return [list(r) for r in session.run(cypher).values()]


def norm_value(v):
    """Turn one cell into a comparable string.
    - NULL/None        -> "NULL"
    - any number       -> rounded to 4 decimals, so 12 (int), 12.0 (float)
                          and Decimal('12.0000') all compare equal
    - everything else  -> str(v)
    """
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float, Decimal)):
        return f"{float(v):.4f}"
    return str(v)


def normalise(rows):
    """Normalise every cell, then sort the rows so row order does not matter."""
    return sorted(tuple(norm_value(v) for v in row) for row in rows)


def cpu_name():
    """Human-readable CPU model on macOS, Linux and Windows."""
    try:
        if platform.system() == "Darwin":
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                  capture_output=True, text=True).stdout.strip()
        if platform.system() == "Linux":
            for line in open("/proc/cpuinfo"):
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or platform.machine()


def machine_info():
    """What the numbers were measured on. Docker's view of CPUs/RAM matters most,
    because Postgres and PuppyGraph both run inside Docker."""
    info = {"os": platform.platform(), "python": platform.python_version(),
            "host_cpu": cpu_name(),
            "host_logical_cpus": os.cpu_count()}
    try:
        out = subprocess.run(
            ["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.ServerVersion}}"],
            capture_output=True, text=True, timeout=30).stdout.split()
        info["docker_cpus"] = int(out[0])
        info["docker_mem_gib"] = round(int(out[1]) / 2**30, 1)
        info["docker_version"] = out[2]
        info["puppygraph_image"] = subprocess.run(
            ["docker", "inspect", "--format", "{{.Image}}", "puppygraph"],
            capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:  # docker CLI missing or containers not running
        info["docker_error"] = str(e)
    return info
