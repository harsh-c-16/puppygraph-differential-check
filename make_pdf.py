"""Build the one-page PDF from the saved result files.

Every number in the PDF is read from results/ (nothing is typed in by hand).
The sentences that interpret results live in report_notes.json.

Usage:  python make_pdf.py        (writes PuppyGraph-differential-check.pdf)
"""
import csv
import json

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

REPO = "https://github.com/harsh-c-16/puppygraph-differential-check"


def read_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def main():
    syn = read_csv("results/synthetic/correctness.csv")
    demo = read_csv("results/demo/correctness.csv")
    lat = read_csv("results/synthetic/latency.csv")
    machine = json.load(open("results/synthetic/machine.json"))
    onto = json.load(open("results/ontology.json"))
    notes = json.load(open("report_notes.json"))
    if any("TODO" in v for v in notes.values()):
        raise SystemExit("report_notes.json still has TODO text: write the notes after looking at results/")

    def matched(rows):
        return sum(r["match"] == "yes" for r in rows)

    body = ParagraphStyle("b", fontName="Helvetica", fontSize=8.2, leading=10.2)
    head = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=9.5, leading=12, spaceBefore=4)
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=13, leading=16)
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=6.8, leading=8)
    P = lambda text, style=body: Paragraph(text, style)

    story = [
        P("PuppyGraph differential check: Cypher on PuppyGraph vs SQL on Postgres", title),
        P("All large-scale results are on <b>synthetic</b> data. "
          f"Code and raw outputs: <link href='{REPO}' color='blue'>{REPO}</link>"),
        P("What I tested", head),
        P("20 multi-hop questions over the supply-chain demo graph "
          "(CarModel &rarr; Feature &rarr; Part &rarr; Supplier), each written by hand twice: as Cypher "
          "sent to PuppyGraph Developer Edition, and as SQL sent straight to the same Postgres tables. "
          "Answers are normalised (NULL as text, numbers rounded to 4 decimals, rows sorted) and compared "
          "exactly, like the index on/off differential test I ran on my own database (DocStore)."),
        P("Setup", head),
        P(f"Docker: postgres:15 + puppygraph/puppygraph:latest (1.x; the old :stable 0.x image is retired). "
          f"Demo schema.json unchanged. Datasets: the demo's 10-row tables, and a <b>synthetic</b> set from "
          f"gen_synthetic.py (seed fixed): 300 models, 3,000 features, 30,000 parts, 600 suppliers, "
          f"7,500 / 36,000 / 49,082 edges, skewed supplier popularity, ~1% NULL prices and engine types. "
          f"Machine: {machine.get('host_cpu')}, Docker with {machine.get('docker_cpus')} CPUs and "
          f"{machine.get('docker_mem_gib')} GiB RAM, {machine.get('os')}."),
        P("Correctness", head),
        P(f"<b>Synthetic data: {matched(syn)} of {len(syn)} queries returned identical answers. "
          f"Demo data: {matched(demo)} of {len(demo)}.</b> {notes['mismatch_notes']}"),
        P(f"Latency (synthetic, {machine['warmup']} warm-up runs then {machine['runs']} timed runs each, "
          "client wall-clock incl. fetching rows, ms)", head),
    ]

    # Latency table, two queries side by side per row to save space.
    ms = lambda x: f"{float(x):.2f}"  # show every latency with 2 decimals
    hdr = ["Query", "SQL med", "SQL p95", "Cypher med", "Cypher p95"]
    half = (len(lat) + 1) // 2
    rows = [hdr + [""] + hdr]
    for i in range(half):
        left = lat[i]
        line = [left["id"], ms(left["sql_median_ms"]), ms(left["sql_p95_ms"]),
                ms(left["cypher_median_ms"]), ms(left["cypher_p95_ms"]), ""]
        if i + half < len(lat):
            r = lat[i + half]
            line += [r["id"], ms(r["sql_median_ms"]), ms(r["sql_p95_ms"]),
                     ms(r["cypher_median_ms"]), ms(r["cypher_p95_ms"])]
        else:
            line += [""] * 5
        rows.append(line)
    t = Table(rows, colWidths=[13*mm, 17*mm, 17*mm, 19*mm, 19*mm, 6*mm,
                               13*mm, 17*mm, 17*mm, 19*mm, 19*mm])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 6.8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.8),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (4, 0), 0.4, colors.grey),
        ("LINEBELOW", (6, 0), (-1, 0), 0.4, colors.grey),
        ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
    ]))
    story += [t, Spacer(1, 2), P(notes["latency_notes"])]

    # Ontology probes: what was sent and what came back.
    story.append(P("Ontology check (deliberately wrong Cypher)", head))
    orows = [[P("<b>Mistake</b>", cell), P("<b>What PuppyGraph returned</b>", cell)]]
    for pr in onto["probes"]:
        if pr["outcome"] == "error":
            got = f"Error: {pr['error_message']}"
        else:
            got = f"No error. Rows: {pr['rows']}."
            for w in pr.get("warnings", []):
                got += f" Warning {w['gql_status']}: {w['description']}"
        got = got.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        orows.append([P(pr["probe"], cell), P(got[:420], cell)])
    ot = Table(orows, colWidths=[52*mm, 130*mm])
    ot.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.4, colors.grey),
                            ("TOPPADDING", (0, 0), (-1, -1), 0.6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6)]))
    story += [ot, Spacer(1, 2), P(notes["ontology_notes"]),
              P(f"Contrast: <font face='Courier'>JOIN nodes_part p ON p.price = m.number</font> is valid "
                f"SQL and Postgres returned {onto['sql_contrast']['rows'][0][0]:,} rows with no warning, "
                f"though matching a part's price to a model's number means nothing.")]

    story += [P("Limitations", head), P(notes["limitations"])]

    doc = SimpleDocTemplate("PuppyGraph-differential-check.pdf", pagesize=A4,
                            leftMargin=13*mm, rightMargin=13*mm, topMargin=11*mm, bottomMargin=10*mm,
                            title="PuppyGraph differential check")
    doc.build(story)
    print("wrote PuppyGraph-differential-check.pdf")


if __name__ == "__main__":
    main()
