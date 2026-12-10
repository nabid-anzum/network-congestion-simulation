#!/usr/bin/env python3

import csv
import json
import math
import sys
import os
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import StrMethodFormatter

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    Image, PageBreak, KeepTogether
)

repo = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()

figures = out / "figures"
figures.mkdir(exist_ok=True)

def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))

def read_json(path):
    return json.loads(path.read_text())

rows = read_csv(repo / "analysis/tables/baseline-aggregates.csv")
sensitivity = read_csv(repo / "analysis/tables/parameter-sensitivity.csv")
recommendations = read_csv(repo / "analysis/tables/recommendations.csv")
demo = read_csv(repo / "demo-evidence/summary.csv")

audit = read_json(repo / "results/queue-audit.json")
replay = read_json(repo / "repro/validation/reproduction-summary.json")
topology = read_json(repo / "results/topology-review.json")

assert len(rows) == 36
assert len(sensitivity) == 72
assert len(recommendations) == 18
assert len(demo) == 3
assert audit["status"] == "PASSED"
assert replay["status"] == "PASSED"

algorithms = ("dcqcn", "timely", "hpcc")
patterns = ("all_reduce", "many_to_one", "background")

labels = {
    "all_reduce": "Ring approximation",
    "many_to_one": "Incast",
    "background": "Background",
    "nsu_proxy": "NSU proxy",
    "multi_plane": "Larger fabric",
    "nominal": "Nominal",
    "high_bulk": "Higher bulk",
    "ecn_half": "ECN half",
    "ecn_double": "ECN double",
    "ai_half": "AI half",
    "ai_double": "AI double",
}

palette = {
    "dcqcn": "#2166AC",
    "timely": "#D98C10",
    "hpcc": "#168579"
}

lookup = {
    (r["topology"], r["traffic"], r["load"], r["algorithm"]): r
    for r in rows
}

assert len(lookup) == 36

supported = [
    r for r in recommendations
    if r["decision"] == "candidate_supported_exploratory"
]

assert len(supported) == 1
candidate = supported[0]

assert (
    candidate["topology"],
    candidate["traffic"],
    candidate["algorithm"],
    candidate["development_selected_profile"]
) == ("multi_plane", "many_to_one", "dcqcn", "ecn_half")

nominal_improvement = float(candidate["nominal_improvement_pct"])
high_improvement = float(candidate["high_bulk_improvement_pct"])

dc = lookup[("multi_plane", "background", "high_bulk", "dcqcn")]
hp = lookup[("multi_plane", "background", "high_bulk", "hpcc")]

reduction = 100 * (
    1 - float(hp["short_fct_p95_us_mean"])
    / float(dc["short_fct_p95_us_mean"])
)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.labelcolor": "#243247",
    "xtick.color": "#243247",
    "ytick.color": "#243247",
})

def baseline_chart(field, ylabel, filename, total=False):
    fig, ax = plt.subplots(figsize=(8.6, 4.5), layout="constrained")
    x = np.arange(3)

    for i, algorithm in enumerate(algorithms):
        selected = [
            lookup[("multi_plane", pattern, "high_bulk", algorithm)]
            for pattern in patterns
        ]

        key = field + ("_total" if total else "_mean")
        values = [float(r[key]) for r in selected]

        errors = None if total else [
            float(r[field + "_sd"]) for r in selected
        ]

        ax.bar(
            x + (i - 1) * .25,
            values,
            width=.23,
            label=algorithm.upper(),
            color=palette[algorithm],
            yerr=errors,
            capsize=3,
            zorder=3,
        )

    ax.set_xticks(x, [labels[p] for p in patterns])
    ax.set_ylabel(ylabel)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y", alpha=.22, zorder=0)
    ax.legend(loc="upper center", ncol=3, frameon=False)
    ax.set_title("Larger fabric / higher bulk load", pad=14)

    fig.savefig(figures / filename, dpi=190, facecolor="white")
    plt.close(fig)

baseline_chart("short_fct_p95_us", "Short-flow p95 FCT (us)", "short-fct.png")
baseline_chart("fct_p95_us", "Overall p95 FCT (us)", "overall-fct.png")
baseline_chart("queue_mean_bin_kb", "Mean queue (1,000-byte bins)", "mean-queue.png")
baseline_chart("queue_max_bin_kb", "Peak queue (1,000-byte bins)", "peak-queue.png")
baseline_chart("pfc_pause_frames", "Received pause frames (total)", "pfc.png", True)

profiles = ("ecn_half", "ecn_double", "ai_half", "ai_double")
sindex = {
    (r["topology"], r["traffic"], r["algorithm"], r["profile"]): r
    for r in sensitivity
}

keys = [
    (m, p, a)
    for m in ("nsu_proxy", "multi_plane")
    for p in patterns
    for a in algorithms
]

matrix = np.array([
    [
        float(sindex[k + (profile,)]["mean_short_p95_improvement_pct"])
        for profile in profiles
    ]
    for k in keys
])

limit = max(1, float(np.max(np.abs(matrix))))

fig, ax = plt.subplots(figsize=(9.2, 7.8), layout="constrained")
heat = ax.imshow(matrix, cmap="RdYlGn", vmin=-limit, vmax=limit, aspect="auto")

ax.set_xticks(range(4), [labels[p] for p in profiles])
ax.set_yticks(range(18), [
    f"{labels[m]} / {labels[p]} / {a.upper()}"
    for m, p, a in keys
], fontsize=9)

for i in range(18):
    for j in range(4):
        ax.text(j, i, f"{matrix[i, j]:+.1f}%", ha="center", va="center", fontsize=9)

fig.colorbar(heat, ax=ax, label="Short-flow p95 improvement (%)")
fig.savefig(figures / "sensitivity.png", dpi=190, facecolor="white")
plt.close(fig)

changed = [
    r for r in recommendations
    if r["development_selected_profile"] != "baseline"
]

y = np.arange(len(changed))

fig, ax = plt.subplots(
    figsize=(9.2, max(4.5, len(changed) * .48 + 1.5)),
    layout="constrained"
)

ax.barh(
    y - .18,
    [float(r["nominal_improvement_pct"]) for r in changed],
    .32, color="#2166AC", label="Nominal"
)

ax.barh(
    y + .18,
    [float(r["high_bulk_improvement_pct"]) for r in changed],
    .32, color="#168579", label="Higher bulk"
)

ax.set_yticks(y, [
    f'{labels[r["topology"]]} / {labels[r["traffic"]]} / {r["algorithm"].upper()}'
    for r in changed
], fontsize=9)

ax.invert_yaxis()
ax.axvline(0, color="#475569", linewidth=1)
ax.grid(axis="x", alpha=.2)
ax.set_xlabel("Held-out short-flow p95 improvement (%)")
ax.legend(frameon=False, ncol=2)

fig.savefig(figures / "heldout.png", dpi=190, facecolor="white")
plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")

for ax, model in zip(axes, topology["models"]):
    leaves = model["inferred_leaf_switches"]
    spines = model["inferred_spine_switches"]

    lx = np.linspace(.07, .93, leaves)
    sx = np.linspace(.22, .78, spines)

    for x in sx:
        for l in lx:
            ax.plot([x, l], [.78, .44], color="#94A3B8", linewidth=.7)

    ax.scatter(sx, [.78] * spines, marker="s", s=300, color="#475569", zorder=3)
    ax.scatter(lx, [.44] * leaves, marker="s", s=170, color="#2166AC", zorder=3)

    for x, leaf in zip(lx, model["leaf_details"]):
        ax.plot([x, x], [.42, .20], color="#94A3B8")
        ax.text(x, .13, str(leaf["host_links"]), ha="center", fontsize=10, color="#168579")

    ax.text(.5, .01, "Hosts attached per leaf", ha="center", fontsize=10)
    ax.set_title(f'{labels[model["model"]]}: {model["hosts"]} hosts')
    ax.set_xlim(0, 1)
    ax.set_ylim(-.06, 1)
    ax.axis("off")

fig.savefig(figures / "topologies.png", dpi=190, facecolor="white")
plt.close(fig)

summary = {
    "background_short_p95_reduction_pct": reduction,
    "nominal_tuning_improvement_pct": nominal_improvement,
    "high_bulk_tuning_improvement_pct": high_improvement,
    "original_simulations": 289,
    "clean_reproduction_simulations": 289,
    "demo_simulations": 3,
    "defense_rehearsal_simulations": 3,
    "original_completed_flows": 88536,
    "research_queue_samples": audit["queue_samples_verified"],
    "raw_reproduction_matches": replay["identical_raw_measurement_files"],
    "demo": demo,
}

(out / "report-data.json").write_text(
    json.dumps(summary, indent=2) + "\n"
)

NAVY = colors.HexColor("#17324D")
TEAL = colors.HexColor("#168579")
GRAY = colors.HexColor("#475569")

styles = getSampleStyleSheet()

styles.add(ParagraphStyle(
    name="ResearchBody",
    fontName="Helvetica",
    fontSize=10.6,
    leading=15,
    textColor=colors.HexColor("#233244"),
    spaceAfter=8,
))

styles.add(ParagraphStyle(
    name="ResearchHeading",
    fontName="Helvetica-Bold",
    fontSize=19,
    leading=24,
    textColor=NAVY,
    spaceAfter=13,
))

styles.add(ParagraphStyle(
    name="ResearchCaption",
    fontName="Helvetica",
    fontSize=8.5,
    leading=11.5,
    textColor=GRAY,
    spaceAfter=10,
))

styles.add(ParagraphStyle(
    name="ResearchCell",
    fontName="Helvetica",
    fontSize=8.5,
    leading=11,
))

story = []

def p(value):
    story.append(Paragraph(escape(value), styles["ResearchBody"]))

def heading(value):
    story.append(Paragraph(escape(value), styles["ResearchHeading"]))

def page():
    story.append(PageBreak())

def table(data, widths=None):
    cells = [
        [Paragraph(escape(str(v)), styles["ResearchCell"]) for v in row]
        for row in data
    ]

    t = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")

    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE8F0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6F9")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, 0), .6, NAVY),
    ]))

    story.append(t)
    story.append(Spacer(1, 10))

def figure(filename, caption, max_height=350):
    path = figures / filename
    from PIL import Image as PILImage

    with PILImage.open(path) as im:
        w, h = im.size

    width = min(465, max_height * w / h)
    height = width * h / w

    story.append(KeepTogether([
        Image(str(path), width=width, height=height),
        Paragraph(escape(caption), styles["ResearchCaption"]),
    ]))

story.append(Spacer(1, 35))
story.append(Paragraph("NORTH SOUTH UNIVERSITY", styles["Heading2"]))
story.append(Spacer(1, 30))

story.append(Paragraph(
    "Simulating Network Congestion",
    ParagraphStyle(
        "CoverTitle", fontName="Helvetica-Bold",
        fontSize=32, leading=38, textColor=NAVY,
        spaceAfter=18
    )
))

p("Comparative evaluation of DCQCN, TIMELY and HPCC")
p("MSc research project | CSE 598 | Academic review copy | December 2026")
p("Prepared by: Nabid Anzum")
student_id_file = os.environ.get("MSC_ID_FILE")
if student_id_file:
    student_id = Path(student_id_file).read_text().strip()
    assert student_id.isdigit() and len(student_id) == 10
    p("Student ID: " + student_id)

story.append(Spacer(1, 25))

heading("Abstract")

p(
    "This study uses the official HPCC ns-3 simulator to compare three "
    "congestion-control algorithms under two provisional network models, "
    "three traffic patterns and two bulk-load levels."
)

p(
    "The original campaign contains 289 simulation executions and "
    "88,536 completed flow records. HPCC achieved the lowest mean "
    "run-level short-flow p95 and mean and peak queue occupancy in all "
    "12 baseline scenarios. DCQCN and TIMELY achieved lower overall p95 "
    "flow completion times."
)

p(
    f"Earlier ECN marking for DCQCN under larger-network incast improved "
    f"held-out short-flow p95 by {nominal_improvement:.2f}% at nominal "
    f"load and {high_improvement:.2f}% at higher bulk load."
)

p(
    "A separate clean simulator build reproduced all 867 raw measurement "
    "files exactly. The current network models remain provisional and "
    "the parameter recommendation is exploratory."
)

p("Repository: https://github.com/nabid-anzum/network-congestion-simulation")

page()
heading("1. Research problem and congestion control")

p(
    "Competing traffic can increase switch queues, delay flow completion "
    "and trigger priority flow control. This project evaluates how "
    "different congestion signals affect performance in simulated "
    "data-center networks."
)

table([
    ["Algorithm", "Congestion signal", "Control approach"],
    ["DCQCN [1]", "ECN marks", "Feedback-based sender rate adjustment"],
    ["TIMELY [2]", "Round-trip time", "Rate adjustment using delay and gradients"],
    ["HPCC [3]", "In-network telemetry", "Rate control informed by link-load measurements"],
], [82, 140, 245])

p(
    "The study evaluates the implementations supplied by the official "
    "HPCC simulator, rather than claiming independent implementations "
    "of the algorithms."
)

heading("2. Network models")

table([
    ["Parameter", "NSU proxy", "Larger fabric"],
    ["Hosts", 16, 64],
    ["Leaf / spine switches", "4 / 2", "8 / 4"],
    ["Links", 24, 96],
    ["Bandwidth per link", "100 Gbps", "100 Gbps"],
    ["Propagation delay", "1 us", "1 us"],
    ["Access/uplink oversubscription", "2:1", "2:1"],
], [205, 131, 131])

figure(
    "topologies.png",
    "Figure 1. Audited simulated graphs. Hosts are grouped by leaf switch.",
    190
)

p(
    "The NSU model is an assumed North South University proxy. "
    "The larger fabric has shared leaf switches and single-homed "
    "hosts; it does not establish independent host-facing planes."
)

page()
heading("3. Experimental methodology")

table([
    ["Traffic pattern", "Implementation"],
    ["All-reduce approximation", "Eight-rank rings; 14 scheduled phases; no collective barriers."],
    ["Many-to-one", "Simultaneous incast toward one receiver."],
    ["Background", "Seeded randomized short and bulk flows."],
], [140, 327])

p(
    "The higher bulk-load workload increases bulk payload sizes by 50%, "
    "while preserving short flows, destinations and arrival times."
)

table([
    ["Parameter profile", "ECN Kmin / Kmax", "AI multiplier"],
    ["Baseline", "400 / 1600", "1.0"],
    ["ECN half", "200 / 800", "1.0"],
    ["ECN double", "800 / 3200", "1.0"],
    ["AI half", "400 / 1600", "0.5"],
    ["AI double", "400 / 1600", "2.0"],
], [155, 156, 156])

p(
    "ECN thresholds are expressed as the original simulator configuration "
    "values. AI and HAI are scaled together for DCQCN and TIMELY; "
    "HPCC uses the AI adjustment."
)

table([
    ["Original experiment stage", "Executions"],
    ["Functional smoke tests", 3],
    ["Pilot", 18],
    ["Repeated baseline", 108],
    ["Development tuning", 144],
    ["Additional held-out evaluation", 16],
    ["Total", 289],
], [350, 117])

p(
    "Two workload seeds were used to select parameters and a third "
    "held-out seed evaluated the selected settings. All paired algorithm "
    "comparisons use identical topology and workload inputs."
)

page()
heading("4. Measurement definitions")

p("FCT measures flow completion duration. A short flow has a payload of at most 65,536 bytes. The p95 statistic uses the nearest-rank definition.")

p("Queue occupancy is sampled at 100 ns intervals and represented using 1,000-byte histogram bins. Mean and maximum bin values approximate sampled occupancy, not exact continuous queue length.")

p("PFC counts represent received pause frames. They do not measure cumulative pause duration or the number of unique congestion episodes.")

p("Baseline figures report means of three run-level statistics, with sample standard deviation error bars. PFC totals are summed across the three runs.")

p("The original experimental campaign completed every offered flow. Statistical results remain descriptive; three workload seeds are insufficient for broad claims of statistical significance.")

heading("5. Short-flow latency")

figure(
    "short-fct.png",
    "Figure 2. Larger fabric, higher bulk load. Mean of three run-level p95 values; error bars show sample SD."
)

p(
    f"HPCC reduced short-flow p95 by {reduction:.2f}% relative to "
    "DCQCN in the larger high-bulk background scenario. Across all "
    "12 baseline scenarios, HPCC achieved the lowest mean short-flow p95."
)

page()
heading("6. Overall latency and queue occupancy")

figure(
    "overall-fct.png",
    "Figure 3. Overall p95 FCT. Lower is better; error bars show sample SD.",
    240
)

p("DCQCN achieved the lowest mean overall p95 in nine baseline scenarios, while TIMELY achieved the lowest in three. HPCC's short-flow advantage therefore involves a trade-off.")

figure(
    "peak-queue.png",
    "Figure 4. Peak sampled queue occupancy, expressed in histogram bins.",
    240
)

p("HPCC achieved the lowest mean peak queue occupancy in all 12 baseline scenarios.")

page()
heading("7. Mean queue occupancy and PFC")

figure(
    "mean-queue.png",
    "Figure 5. Mean sampled queue occupancy; error bars show sample SD.",
    240
)

figure(
    "pfc.png",
    "Figure 6. Received PFC pause frames summed across three trials.",
    240
)

p(
    "In the larger high-bulk incast scenario, the baseline trials "
    "recorded 394 pause frames for DCQCN, 433 for TIMELY and zero "
    "for HPCC. These results are specific to the simulated workloads."
)

page()
heading("8. Parameter sensitivity")

figure(
    "sensitivity.png",
    "Figure 7. Mean paired short-flow p95 improvement across two development seeds. Positive is better.",
    490
)

p(
    "The one-factor-at-a-time sensitivity analysis tests earlier and "
    "later ECN marking and slower or faster sender rate increases. "
    "All 72 parameter sensitivity results are retained in the "
    "published numerical evidence."
)

page()
heading("9. Held-out parameter evaluation")

figure(
    "heldout.png",
    "Figure 8. Selected non-baseline profiles evaluated on the held-out workload."
)

p(
    f"Halving the DCQCN ECN thresholds to 200/800 improved held-out "
    f"short-flow p95 by {nominal_improvement:.2f}% and "
    f"{high_improvement:.2f}% at the two tested load levels."
)

p(
    "This was the only changed configuration satisfying the exploratory "
    "recommendation rule. The rule requires at least 1% improvement "
    "at both held-out loads and compliance with completion, overall FCT, "
    "queue and PFC guardrails."
)

p(
    "The 1% threshold is a post-hoc research choice. Retaining the baseline "
    "elsewhere is a conservative decision, not proof of global optimality."
)

heading("10. Live software demonstration")

data = [["Algorithm", "Flows", "Short p95 us", "Overall p95 us", "Peak queue", "PFC"]]

for r in demo:
    data.append([
        r["algorithm"].upper(),
        r["completed_flows"],
        f'{float(r["short_fct_p95_us"]):.3f}',
        f'{float(r["fct_p95_us"]):.3f}',
        r["queue_max_bin_kb"],
        r["pfc_pause_frames"],
    ])

table(data, [75, 48, 88, 92, 92, 72])

p("The demonstration executes fresh ns-3 simulations rather than merely displaying previously saved results.")

for model in ("nsu_proxy", "multi_plane"):
    page()
    heading("Appendix: " + labels[model] + " baseline results")

    data = [[
        "Traffic", "Load", "Algorithm", "Short p95", "Overall p95",
        "Mean queue", "Peak queue", "PFC"
    ]]

    for pattern in patterns:
        for load in ("nominal", "high_bulk"):
            for algorithm in algorithms:
                r = lookup[(model, pattern, load, algorithm)]

                data.append([
                    labels[pattern],
                    labels[load],
                    algorithm.upper(),
                    f'{float(r["short_fct_p95_us_mean"]):.2f}',
                    f'{float(r["fct_p95_us_mean"]):.2f}',
                    f'{float(r["queue_mean_bin_kb_mean"]):.2f}',
                    f'{float(r["queue_max_bin_kb_mean"]):.1f}',
                    r["pfc_pause_frames_total"],
                ])

    table(data, [80, 57, 58, 59, 59, 59, 59, 36])

    p(
        "FCT units are microseconds. Queue measurements are "
        "1,000-byte histogram bins. PFC entries are totals across "
        "three seeds. The full-precision statistics and standard "
        "deviations are available in analysis/tables/."
    )

page()
heading("11. Reproducibility and verification")

table([
    ["Verification", "Observed result"],
    ["Original research executions, including smoke", 289],
    ["Original completed flow records", "88,536"],
    ["Independently audited research cases", 286],
    ["Audited queue samples", f'{audit["queue_samples_verified"]:,}'],
    ["Clean reproduction raw-file matches", "867 / 867"],
    ["Demonstration and rehearsal matches", "18 / 18 (two runs)"],
    ["Total executions including repeats", 584],
], [325, 142])

p(
    "The pinned upstream source, compiler dependencies, exact traffic "
    "inputs, configurations, raw results, validation scripts, logs "
    "and checksums are included in GitHub."
)

p(
    "Clean reproduction was demonstrated on the same VPS. "
    "Reproduction and demonstration runs are not additional "
    "independent statistical trials."
)

heading("12. Limitations and conclusion")

p(
    "Actual NSU cluster specifications and Project 6 RoCEv2 "
    "measurements were unavailable. The larger network does not "
    "implement independent host-facing planes. The ring workload "
    "does not implement synchronized all-reduce."
)

p(
    "HPCC is favorable for short-flow latency and queue occupancy in "
    "the tested models. DCQCN and TIMELY remain competitive for "
    "overall tail completion time. Further calibration, independent "
    "trials and topology refinement are necessary before generalizing."
)

page()
heading("References and supporting materials")

for ref in [
    "[1] Y. Zhu et al. Congestion Control for Large-Scale RDMA Deployments. ACM SIGCOMM, 2015, pp. 523-536. https://doi.org/10.1145/2785956.2787484",
    "[2] R. Mittal et al. TIMELY: RTT-based Congestion Control for the Datacenter. ACM SIGCOMM, 2015, pp. 537-550. https://doi.org/10.1145/2785956.2787510",
    "[3] Y. Li et al. HPCC: High Precision Congestion Control. ACM SIGCOMM, 2019, pp. 44-58. https://doi.org/10.1145/3341302.3342085",
    "[4] Official HPCC simulator: https://github.com/alibaba-edu/High-Precision-Congestion-Control",
]:
    p(ref)

p("Pinned simulator commit: 9f4be2a9ead8a90e8bf732c66bd758c00e58e5be.")

heading("Research package")

for entry in [
    "START-HERE.md - professor submission guide.",
    "evidence/ - original raw experiment evidence.",
    "analysis/ - complete numerical results and original vector figures.",
    "repro/validation/ - clean-build and reproduction evidence.",
    "demo-evidence/ - actual live demonstration execution.",
    "docs/topology-review.md - network-model fidelity limitations.",
    "docs/reproduction.md - simulator reproduction instructions.",
    "docs/live-demo.md - configurable demonstration instructions.",
]:
    p(entry)

def footer(canvas, doc):
    canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
    canvas.line(50, 39, A4[0] - 50, 39)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(GRAY)
    canvas.drawString(50, 25, "Network congestion | MSc research | NSU")
    canvas.drawRightString(A4[0] - 50, 25, str(doc.page))

doc = SimpleDocTemplate(
    str(out / "research-report.pdf"),
    pagesize=A4,
    leftMargin=50,
    rightMargin=50,
    topMargin=48,
    bottomMargin=48,
    title="Simulating Network Congestion",
    author="Nabid Anzum",
    subject="Comparative network simulation research",
)

doc.build(story, onFirstPage=footer, onLaterPages=footer)

print("Report PDF generated.")
print("Report-ready figures:", len(list(figures.glob("*.png"))))
