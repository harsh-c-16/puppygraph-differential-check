"""Generate a SYNTHETIC supply-chain dataset with the same tables and columns
as PuppyGraph's supply-chain demo (CarModel -> Feature -> Part -> Supplier).

Everything here is made up. A fixed seed makes it reproducible: running this
script twice gives byte-identical CSV files.

Usage:  python gen_synthetic.py            (writes data/synthetic/*.csv)
"""
import csv
import os
import random

SEED = 20261218
N_MODELS, N_FEATURES, N_PARTS, N_SUPPLIERS = 300, 3_000, 30_000, 600
FEATURES_PER_MODEL = 25      # 300 * 25  = 7,500 with_feature edges
PARTS_PER_FEATURE = 12       # 3000 * 12 = 36,000 is_composed_of edges
N_COMMON_PARTS = 300         # small pool of "bolts and screws" used everywhere
COMMON_SHARE = 0.20          # 20% of part picks come from that pool
NULL_RATE = 0.01             # ~1% NULL prices / engine types, to test NULL handling

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "synthetic")
rng = random.Random(SEED)


def write(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def maybe_null(value):
    # Empty string in the CSV becomes NULL when Postgres loads it with COPY ... CSV.
    return "" if rng.random() < NULL_RATE else value


def main():
    os.makedirs(OUT, exist_ok=True)

    models = [f"m_{i}" for i in range(1, N_MODELS + 1)]
    features = [f"f_{i}" for i in range(1, N_FEATURES + 1)]
    parts = [f"p_{i}" for i in range(1, N_PARTS + 1)]
    suppliers = [f"s_{i}" for i in range(1, N_SUPPLIERS + 1)]

    # ---- nodes -------------------------------------------------------------
    write("nodes_car_model.csv",
          ["vertex_id", "name", "number", "year", "type", "engine_type", "size", "seats"],
          [[m, f"Model {i:04d}", i, rng.randint(2015, 2026),
            rng.choice(["Sedan", "Coupe", "SUV", "Truck", "Hatchback"]),
            maybe_null(rng.choice(["Gasoline", "Electric", "Hybrid", "Diesel"])),
            rng.choice(["Compact", "Mid", "Large"]), rng.choice([2, 4, 5, 7])]
           for i, m in enumerate(models, 1)])

    write("nodes_feature.csv", ["vertex_id", "name", "number", "type", "state"],
          [[f, f"Feature {i:04d}", f"F{i:04d}", rng.choice(["Optional", "Standard"]),
            rng.choice(["Available", "N/A"])] for i, f in enumerate(features, 1)])

    # Prices are log-normal (many cheap parts, few expensive ones), whole numbers.
    write("nodes_part.csv", ["vertex_id", "name", "number", "price", "date"],
          [[p, f"Part {i:05d}", f"P{i:05d}",
            maybe_null(max(1, int(rng.lognormvariate(4.5, 1.2)))),
            f"{rng.randint(2018, 2026)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"]
           for i, p in enumerate(parts, 1)])

    write("nodes_supplier.csv", ["vertex_id", "name", "address", "contact", "phone_number"],
          [[s, f"Supplier {i:04d}", f"{rng.randint(1, 999)} Example Road",
            f"Contact {i:04d}", f"{rng.randint(10**9, 10**10 - 1)}"]
           for i, s in enumerate(suppliers, 1)])

    # ---- edges -------------------------------------------------------------
    # CarModel -> Feature: each model gets 25 distinct features, picked uniformly.
    with_feature = [[m, f, 1.0] for m in models
                    for f in rng.sample(features, FEATURES_PER_MODEL)]
    write("with_feature.csv", ["src_node_id", "dst_node_id", "version"], with_feature)

    # Feature -> Part: 12 distinct parts per feature. 20% of picks come from a
    # small "common" pool so some parts are shared by many features/models.
    common = parts[:N_COMMON_PARTS]
    composed = []
    for f in features:
        chosen = set()
        while len(chosen) < PARTS_PER_FEATURE:
            pool = common if rng.random() < COMMON_SHARE else parts
            chosen.add(rng.choice(pool))
        composed += [[f, p, 1.0] for p in sorted(chosen)]
    write("is_composed_of.csv", ["src_id", "dst_id", "version"], composed)

    # Part -> Supplier: 1, 2 or 3 distinct suppliers per part (mean ~1.63).
    # Supplier popularity is skewed (weight 1/rank^0.9), so s_1 is the busiest.
    weights = [1 / (rank ** 0.9) for rank in range(1, N_SUPPLIERS + 1)]
    supplied = []
    for p in parts:
        k = rng.choices([1, 2, 3], weights=[0.50, 0.37, 0.13])[0]
        chosen = set()
        while len(chosen) < k:
            chosen.add(rng.choices(suppliers, weights=weights)[0])
        supplied += [[p, s, 1.0] for s in sorted(chosen)]
    write("is_supplied_by.csv", ["src_id", "dst_id", "version"], supplied)


if __name__ == "__main__":
    main()
