"""The 20 multi-hop questions. Each one is written twice, by hand:
  - "cypher": run on PuppyGraph (graph view of the Postgres tables, via schema.json)
  - "sql":    run directly on Postgres

Graph shape (edge direction as defined in schema.json):
  (CarModel)-[:with_feature]->(Feature)-[:is_composed_of]->(Part)-[:is_supplied_by]->(Supplier)

Notes on the SQL side:
  - Edge tables are joined to the node tables at both ends, because a graph edge
    only exists if both of its endpoint vertices exist.
  - ORDER BY on ids uses COLLATE "C" (plain byte order). Postgres' default
    en_US collation can sort strings differently from Cypher, which changes
    which rows survive a LIMIT when counts tie.

The IDs used below (s_300, s_100, s_20, m_103, m_1) were picked from the
synthetic data so that answers are neither empty nor huge. On the 10-row demo
data most of these queries return empty or zero results, which is still a valid
comparison.
"""

# Reusable SQL fragment: every complete CarModel->Feature->Part->Supplier path.
PATHS_SQL = """
    nodes_car_model m
    JOIN with_feature   wf ON wf.src_node_id = m.vertex_id
    JOIN nodes_feature  f  ON f.vertex_id    = wf.dst_node_id
    JOIN is_composed_of co ON co.src_id      = f.vertex_id
    JOIN nodes_part     p  ON p.vertex_id    = co.dst_id
    JOIN is_supplied_by sb ON sb.src_id      = p.vertex_id
    JOIN nodes_supplier s  ON s.vertex_id    = sb.dst_id
"""

# Same, but stopping at Part (CarModel->Feature->Part).
MFP_SQL = """
    nodes_car_model m
    JOIN with_feature   wf ON wf.src_node_id = m.vertex_id
    JOIN nodes_feature  f  ON f.vertex_id    = wf.dst_node_id
    JOIN is_composed_of co ON co.src_id      = f.vertex_id
    JOIN nodes_part     p  ON p.vertex_id    = co.dst_id
"""

# Part -> Supplier edges with both endpoints present.
PS_SQL = """
    nodes_part p
    JOIN is_supplied_by sb ON sb.src_id   = p.vertex_id
    JOIN nodes_supplier s  ON s.vertex_id = sb.dst_id
"""

# Cypher for the full 3-hop path, written once.
PATH_CY = ("(m:CarModel)-[:with_feature]->(f:Feature)"
           "-[:is_composed_of]->(p:Part)-[:is_supplied_by]->(s:Supplier)")

QUERIES = [
    {
        "id": "Q01",
        "question": "Which car models are affected if supplier s_300 fails? (3 hops, distinct models)",
        "cypher": """
            MATCH (s:Supplier {vertex_id: 's_300'})<-[:is_supplied_by]-(:Part)
                  <-[:is_composed_of]-(:Feature)<-[:with_feature]-(m:CarModel)
            RETURN DISTINCT m.vertex_id""",
        "sql": f"SELECT DISTINCT m.vertex_id FROM {PATHS_SQL} WHERE s.vertex_id = 's_300'",
    },
    {
        "id": "Q02",
        "question": "How many supplier->model paths start at s_300? (path count, no dedup)",
        "cypher": """
            MATCH (s:Supplier {vertex_id: 's_300'})<-[:is_supplied_by]-(:Part)
                  <-[:is_composed_of]-(:Feature)<-[:with_feature]-(:CarModel)
            RETURN count(*)""",
        "sql": f"SELECT count(*) FROM {PATHS_SQL} WHERE s.vertex_id = 's_300'",
    },
    {
        "id": "Q03",
        "question": "How many parts have exactly one supplier?",
        "cypher": """
            MATCH (p:Part)-[:is_supplied_by]->(:Supplier)
            WITH p, count(*) AS n
            WHERE n = 1
            RETURN count(p)""",
        "sql": f"""
            SELECT count(*) FROM (
                SELECT p.vertex_id FROM {PS_SQL}
                GROUP BY p.vertex_id HAVING count(*) = 1) t""",
    },
    {
        "id": "Q04",
        "question": "Which features use at least one single-supplier part?",
        "cypher": """
            MATCH (p:Part)-[:is_supplied_by]->(:Supplier)
            WITH p, count(*) AS n
            WHERE n = 1
            MATCH (f:Feature)-[:is_composed_of]->(p)
            RETURN DISTINCT f.vertex_id""",
        "sql": f"""
            WITH single AS (
                SELECT p.vertex_id FROM {PS_SQL}
                GROUP BY p.vertex_id HAVING count(*) = 1)
            SELECT DISTINCT f.vertex_id
            FROM single
            JOIN is_composed_of co ON co.dst_id = single.vertex_id
            JOIN nodes_feature f   ON f.vertex_id = co.src_id""",
    },
    {
        "id": "Q05",
        "question": "How many car models depend on at least one single-supplier part?",
        "cypher": """
            MATCH (p:Part)-[:is_supplied_by]->(:Supplier)
            WITH p, count(*) AS n
            WHERE n = 1
            MATCH (m:CarModel)-[:with_feature]->(:Feature)-[:is_composed_of]->(p)
            RETURN count(DISTINCT m)""",
        "sql": f"""
            WITH single AS (
                SELECT p.vertex_id FROM {PS_SQL}
                GROUP BY p.vertex_id HAVING count(*) = 1)
            SELECT count(DISTINCT m.vertex_id)
            FROM {MFP_SQL}
            JOIN single ON single.vertex_id = p.vertex_id""",
    },
    {
        "id": "Q06",
        "question": "Top 20 parts by number of distinct car models that use them",
        "cypher": """
            MATCH (m:CarModel)-[:with_feature]->(:Feature)-[:is_composed_of]->(p:Part)
            WITH p, count(DISTINCT m) AS models
            RETURN p.vertex_id, models
            ORDER BY models DESC, p.vertex_id ASC
            LIMIT 20""",
        "sql": f"""
            SELECT p.vertex_id, count(DISTINCT m.vertex_id) AS models
            FROM {MFP_SQL}
            GROUP BY p.vertex_id
            ORDER BY models DESC, p.vertex_id COLLATE "C" ASC
            LIMIT 20""",
    },
    {
        "id": "Q07",
        "question": "Top 10 suppliers ranked by number of distinct car models they reach",
        "cypher": f"""
            MATCH {PATH_CY}
            WITH s, count(DISTINCT m) AS models
            RETURN s.vertex_id, models
            ORDER BY models DESC, s.vertex_id ASC
            LIMIT 10""",
        "sql": f"""
            SELECT s.vertex_id, count(DISTINCT m.vertex_id) AS models
            FROM {PATHS_SQL}
            GROUP BY s.vertex_id
            ORDER BY models DESC, s.vertex_id COLLATE "C" ASC
            LIMIT 10""",
    },
    {
        "id": "Q08",
        "question": "Full lineage: every (part, feature) path linking supplier s_20 to model m_103",
        "cypher": """
            MATCH (s:Supplier {vertex_id: 's_20'})<-[:is_supplied_by]-(p:Part)
                  <-[:is_composed_of]-(f:Feature)<-[:with_feature]-(m:CarModel {vertex_id: 'm_103'})
            RETURN p.vertex_id, f.vertex_id""",
        "sql": f"""
            SELECT p.vertex_id, f.vertex_id FROM {PATHS_SQL}
            WHERE s.vertex_id = 's_20' AND m.vertex_id = 'm_103'""",
    },
    {
        "id": "Q09",
        "question": "Shortest directed path length from model m_103 to supplier s_20 (max 6 hops)",
        "cypher": """
            MATCH path = shortestPath(
                (m:CarModel {vertex_id: 'm_103'})-[*..6]->(s:Supplier {vertex_id: 's_20'}))
            RETURN length(path)""",
        # Breadth-first walk over all three edge tables with a recursive CTE.
        # UNION (not UNION ALL) drops repeated (node, depth) pairs so it stays small.
        "sql": """
            WITH RECURSIVE edges AS (
                SELECT src_node_id AS a, dst_node_id AS b FROM with_feature
                UNION ALL SELECT src_id, dst_id FROM is_composed_of
                UNION ALL SELECT src_id, dst_id FROM is_supplied_by
            ), walk(node, depth) AS (
                SELECT 'm_103'::varchar, 0
                UNION
                SELECT e.b, w.depth + 1 FROM walk w JOIN edges e ON e.a = w.node
                WHERE w.depth < 6
            )
            SELECT min(depth) FROM walk WHERE node = 's_20'""",
    },
    {
        "id": "Q10",
        "question": "How many car models from 2024 or later are affected if s_300 fails?",
        "cypher": """
            MATCH (s:Supplier {vertex_id: 's_300'})<-[:is_supplied_by]-(:Part)
                  <-[:is_composed_of]-(:Feature)<-[:with_feature]-(m:CarModel)
            WHERE m.year >= 2024
            RETURN count(DISTINCT m)""",
        "sql": f"""
            SELECT count(DISTINCT m.vertex_id) FROM {PATHS_SQL}
            WHERE s.vertex_id = 's_300' AND m.year >= 2024""",
    },
    {
        "id": "Q11",
        "question": "How many distinct suppliers do Electric car models depend on?",
        "cypher": f"""
            MATCH {PATH_CY}
            WHERE m.engine_type = 'Electric'
            RETURN count(DISTINCT s)""",
        "sql": f"""
            SELECT count(DISTINCT s.vertex_id) FROM {PATHS_SQL}
            WHERE m.engine_type = 'Electric'""",
    },
    {
        "id": "Q12",
        "question": "Average part price over all model->feature->part paths of m_1 (NULL prices ignored)",
        "cypher": """
            MATCH (m:CarModel {vertex_id: 'm_1'})-[:with_feature]->(:Feature)
                  -[:is_composed_of]->(p:Part)
            RETURN avg(p.price)""",
        "sql": f"SELECT avg(p.price) FROM {MFP_SQL} WHERE m.vertex_id = 'm_1'",
    },
    {
        "id": "Q13",
        "question": "From s_300, distinct parts, features and models reached at hop 1, 2 and 3 (complete paths only)",
        "cypher": """
            MATCH (s:Supplier {vertex_id: 's_300'})<-[:is_supplied_by]-(p:Part)
                  <-[:is_composed_of]-(f:Feature)<-[:with_feature]-(m:CarModel)
            RETURN count(DISTINCT p), count(DISTINCT f), count(DISTINCT m)""",
        "sql": f"""
            SELECT count(DISTINCT p.vertex_id), count(DISTINCT f.vertex_id),
                   count(DISTINCT m.vertex_id)
            FROM {PATHS_SQL} WHERE s.vertex_id = 's_300'""",
    },
    {
        "id": "Q14",
        "question": "Top 10 suppliers by number of parts, with average part price",
        "cypher": """
            MATCH (p:Part)-[:is_supplied_by]->(s:Supplier)
            WITH s, count(p) AS parts, avg(p.price) AS avg_price
            RETURN s.vertex_id, parts, avg_price
            ORDER BY parts DESC, s.vertex_id ASC
            LIMIT 10""",
        "sql": f"""
            SELECT s.vertex_id, count(*) AS parts, avg(p.price) AS avg_price
            FROM {PS_SQL}
            GROUP BY s.vertex_id
            ORDER BY parts DESC, s.vertex_id COLLATE "C" ASC
            LIMIT 10""",
    },
    {
        "id": "Q15",
        "question": "How many parts are not used by any feature? (anti-join)",
        "cypher": """
            MATCH (p:Part)
            OPTIONAL MATCH (f:Feature)-[:is_composed_of]->(p)
            WITH p, count(f) AS n
            WHERE n = 0
            RETURN count(p)""",
        "sql": """
            SELECT count(*) FROM nodes_part p
            WHERE NOT EXISTS (
                SELECT 1 FROM is_composed_of co
                JOIN nodes_feature f ON f.vertex_id = co.src_id
                WHERE co.dst_id = p.vertex_id)""",
    },
    {
        "id": "Q16",
        "question": "How many distinct parts with a NULL price does model m_1 use?",
        "cypher": """
            MATCH (m:CarModel {vertex_id: 'm_1'})-[:with_feature]->(:Feature)
                  -[:is_composed_of]->(p:Part)
            WHERE p.price IS NULL
            RETURN count(DISTINCT p)""",
        "sql": f"""
            SELECT count(DISTINCT p.vertex_id) FROM {MFP_SQL}
            WHERE m.vertex_id = 'm_1' AND p.price IS NULL""",
    },
    {
        "id": "Q17",
        "question": "Distinct parts used per engine type (including models with NULL engine type)",
        "cypher": """
            MATCH (m:CarModel)-[:with_feature]->(:Feature)-[:is_composed_of]->(p:Part)
            RETURN m.engine_type, count(DISTINCT p)""",
        "sql": f"""
            SELECT m.engine_type, count(DISTINCT p.vertex_id) FROM {MFP_SQL}
            GROUP BY m.engine_type""",
    },
    {
        "id": "Q18",
        "question": "How many car models depend on BOTH supplier s_100 and supplier s_300?",
        "cypher": """
            MATCH (:Supplier {vertex_id: 's_100'})<-[:is_supplied_by]-(:Part)
                  <-[:is_composed_of]-(:Feature)<-[:with_feature]-(m:CarModel)
            WITH DISTINCT m
            MATCH (:Supplier {vertex_id: 's_300'})<-[:is_supplied_by]-(:Part)
                  <-[:is_composed_of]-(:Feature)<-[:with_feature]-(m)
            RETURN count(DISTINCT m)""",
        "sql": f"""
            SELECT count(*) FROM (
                SELECT m.vertex_id FROM {PATHS_SQL} WHERE s.vertex_id = 's_100'
                INTERSECT
                SELECT m.vertex_id FROM {PATHS_SQL} WHERE s.vertex_id = 's_300') t""",
    },
    {
        "id": "Q19",
        "question": "How many distinct suppliers are exactly 3 hops from m_1? (variable-length pattern [*3])",
        "cypher": """
            MATCH (m:CarModel {vertex_id: 'm_1'})-[*3]->(s:Supplier)
            RETURN count(DISTINCT s)""",
        "sql": f"SELECT count(DISTINCT s.vertex_id) FROM {PATHS_SQL} WHERE m.vertex_id = 'm_1'",
    },
    {
        "id": "Q20",
        "question": "Sum and count of prices over the distinct parts used by 2026 car models",
        "cypher": """
            MATCH (m:CarModel)-[:with_feature]->(:Feature)-[:is_composed_of]->(p:Part)
            WHERE m.year = 2026
            WITH DISTINCT p
            RETURN sum(p.price), count(p)""",
        "sql": f"""
            SELECT sum(price), count(*) FROM nodes_part
            WHERE vertex_id IN (
                SELECT p.vertex_id FROM {MFP_SQL} WHERE m.year = 2026)""",
    },
]

assert len(QUERIES) == 20
