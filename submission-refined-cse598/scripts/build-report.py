#!/usr/bin/env python3

import csv
import html
import json
import math
import sys

from collections import Counter
from pathlib import Path

pkg, out, private, deps = map(Path, sys.argv[1:])

sys.path.insert(0, str(deps))

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

root = pkg / "evidence/campaign"
figures = out / "figures"

def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def read_json(path):
    return json.loads(path.read_text())

verification = read_json(pkg / "verification.json")

assert verification["status"] == "PASSED"
assert verification["total_successful_recorded_executions"] == 1146
assert verification["clean_reproduction"]["total_exact_file_matches"] == 927

audit = verification["independent_audit"]

assert audit["completed_flows"] == 77834
assert audit["queue_samples"] == 1107876928
assert audit["collective_dependency_checks"] == 5460

rows = read_csv(root / "baseline-aggregates.csv")
cases = read_csv(root / "summary.csv")
recommendations = read_csv(root / "recommendations.csv")
rankings = read_csv(root / "metric-rankings.csv")
heldout = read_csv(root / "heldout-comparison.csv")

assert len(rows) == 36
assert len(cases) == 258
assert len(recommendations) == 18
assert len(rankings) == 64
assert len(heldout) == 36

assert all(
    row["recommended_profile"] == "baseline"
    for row in recommendations
)

assert all(int(row["pfc_pause_frames"]) == 0 for row in cases)

MODELS = ("nsu_proxy", "independent_dual_plane")
LOADS = ("nominal", "high_bulk")
TRAFFIC = ("all_reduce", "many_to_one", "background")
ALGS = ("dcqcn", "timely", "hpcc")

MODEL_NAMES = {
    "nsu_proxy": "NSU representative model",
    "independent_dual_plane": "Independent dual-plane"
}

LOAD_NAMES = {
    "nominal": "Nominal",
    "high_bulk": "1.5x bulk payload"
}

TRAFFIC_NAMES = {
    "all_reduce": "All-reduce",
    "many_to_one": "Many-to-one",
    "background": "Background"
}

PALETTE = {
    "dcqcn": "#24588D",
    "timely": "#C58A27",
    "hpcc": "#138477"
}

DATA = {
    (r["model"], r["traffic"], r["algorithm"], r["load"]): r
    for r in rows
}

assert len(DATA) == 36

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
    "svg.hashsalt": "cse598-refined"
})

figure_info = {}

def save_figure(fig, name):
    png = figures / (name + ".png")
    svg = figures / (name + ".svg")

    fig.savefig(png, dpi=180)
    fig.savefig(svg, metadata={"Date": None})
    plt.close(fig)

    with Image.open(png) as im:
        width, height = im.size

    figure_info[name] = {
        "file": "figures/" + png.name,
        "width": width,
        "height": height
    }

def comparison_plot(metric, ylabel, filename):
    fig, axes = plt.subplots(2, 2, figsize=(10.2, 6.4))

    positions = np.arange(3)
    width = 0.24

    for i, model in enumerate(MODELS):
        for j, load in enumerate(LOADS):
            ax = axes[i, j]

            for k, algorithm in enumerate(ALGS):
                selected = [
                    DATA[model, traffic, algorithm, load]
                    for traffic in TRAFFIC
                ]

                values = [
                    float(r[metric + "_mean"])
                    for r in selected
                ]

                lower = [
                    max(0, v - float(r[metric + "_min"]))
                    for v, r in zip(values, selected)
                ]

                upper = [
                    max(0, float(r[metric + "_max"]) - v)
                    for v, r in zip(values, selected)
                ]

                ax.bar(
                    positions + (k - 1) * width,
                    values,
                    width=width,
                    color=PALETTE[algorithm],
                    label=algorithm.upper(),
                    yerr=[lower, upper],
                    error_kw={
                        "elinewidth": 0.8,
                        "capsize": 2,
                        "ecolor": "#414141"
                    }
                )

            ax.set_title(
                MODEL_NAMES[model] + " | " + LOAD_NAMES[load]
            )

            ax.set_xticks(
                positions,
                ["All-reduce", "Many-to-one", "Background"]
            )

            ax.set_ylabel(ylabel)
            ax.set_ylim(bottom=0)
            ax.grid(axis="y", alpha=.18)
            ax.set_axisbelow(True)

    handles, labels = axes[0, 0].get_legend_handles_labels()

    fig.legend(
        handles, labels,
        loc="upper center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(.5, .99)
    )

    fig.subplots_adjust(
        left=.09, right=.98,
        bottom=.09, top=.89,
        hspace=.43, wspace=.30
    )

    save_figure(fig, filename)

comparison_plot(
    "short_fct_p95_us",
    "Short-flow p95 FCT (us)",
    "short-flow-fct"
)

comparison_plot(
    "overall_fct_p95_us",
    "Overall p95 FCT (us)",
    "overall-fct"
)

comparison_plot(
    "queue_mean_bin_kb",
    "Mean queue bin (kB)",
    "mean-queue"
)

comparison_plot(
    "queue_peak_bin_kb",
    "Peak queue bin (kB)",
    "peak-queue"
)

# Maximum collective completion time, aggregated across seeds.

fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.8))

for i, model in enumerate(MODELS):
    ax = axes[i]

    for k, alg in enumerate(ALGS):
        selected = [
            DATA[model, "all_reduce", alg, load]
            for load in LOADS
        ]

        values = [
            float(r["collective_max_us_mean"])
            for r in selected
        ]

        ax.bar(
            np.arange(2) + (k - 1) * .24,
            values,
            width=.24,
            color=PALETTE[alg],
            label=alg.upper(),
            yerr=[
                [
                    max(0, v - float(r["collective_max_us_min"]))
                    for v, r in zip(values, selected)
                ],
                [
                    max(0, float(r["collective_max_us_max"]) - v)
                    for v, r in zip(values, selected)
                ]
            ],
            error_kw={"capsize": 2, "elinewidth": .8}
        )

    ax.set_title(MODEL_NAMES[model])
    ax.set_xticks(np.arange(2), ["Nominal", "High bulk"])
    ax.set_ylabel("Maximum collective completion (us)")
    ax.grid(axis="y", alpha=.18)
    ax.set_axisbelow(True)
    ax.set_ylim(bottom=0)

handles, labels = axes[0].get_legend_handles_labels()

fig.legend(
    handles, labels,
    loc="upper center", ncol=3, frameon=False
)

fig.subplots_adjust(
    left=.09, right=.98, bottom=.13,
    top=.81, wspace=.32
)

save_figure(fig, "collective-completion")

# PFC feasibility test: distinguish single-seed results
# from the refined balanced-rail campaign.

dual = read_csv(
    pkg / "evidence/dual-plane/summary.csv"
)

assert len(dual) == 6

fig, ax = plt.subplots(figsize=(9, 4.8))

for k, profile in enumerate(("single_rail", "balanced_rails")):
    values = [
        int(next(
            r["pfc_pause_frames"] for r in dual
            if r["algorithm"] == alg and r["profile"] == profile
        ))
        for alg in ALGS
    ]

    bars = ax.bar(
        np.arange(3) + (k - .5) * .34,
        values,
        width=.34,
        color=["#8291A1", "#138477"][k],
        label=["Single rail", "Balanced rails"][k]
    )

    ax.bar_label(bars, padding=3)

ax.set_xticks(np.arange(3), [a.upper() for a in ALGS])
ax.set_ylabel("PFC pause frames")
ax.set_title("Dual-plane incast feasibility: one seed, high bulk")
ax.set_ylim(0, 175)
ax.legend(frameon=False)
ax.grid(axis="y", alpha=.18)
ax.set_axisbelow(True)
fig.tight_layout()

save_figure(fig, "pfc-pauses")

# Actual held-out results for the three changed candidates.

changed = [
    r for r in recommendations
    if r["development_selected_profile"] != "baseline"
]

assert len(changed) == 3

labels = [
    "NSU background\nDCQCN / ECN double",
    "NSU background\nHPCC / AI half",
    "Dual-plane incast\nDCQCN / ECN half"
]

fig, ax = plt.subplots(figsize=(10.2, 5.2))

for k, field in enumerate((
    "nominal_improvement_pct",
    "high_bulk_improvement_pct"
)):
    values = [float(r[field]) for r in changed]

    bars = ax.bar(
        np.arange(3) + (k - .5) * .34,
        values,
        width=.34,
        color=["#24588D", "#138477"][k],
        label=["Nominal", "High bulk"][k]
    )

    ax.bar_label(bars, fmt="%.2f%%", padding=3)

ax.axhline(0, color="#666666", linewidth=.8)

ax.axhline(
    1, color="#A33B3B", linestyle="--",
    linewidth=1.2, label="Required improvement: 1%"
)

ax.set_xticks(np.arange(3), labels)
ax.set_ylabel("Short-flow p95 improvement (%)")
ax.set_ylim(-11, 12)
ax.legend(frameon=False, loc="upper left")
ax.grid(axis="y", alpha=.18)
ax.set_axisbelow(True)
fig.tight_layout()

save_figure(fig, "heldout-tuning")

# Source-derived result summaries.

def winners(metric):
    return Counter(
        r["best_algorithms"] for r in rankings
        if r["metric"] == metric
    )

assert winners("short_fct_p95_us_mean") == {"hpcc": 12}
assert winners("queue_mean_bin_kb_mean") == {"hpcc": 12}
assert winners("queue_peak_bin_kb_mean") == {"hpcc": 12}
assert winners("overall_fct_p95_us_mean") == {
    "dcqcn": 9, "timely": 3
}
assert winners("collective_max_us_mean") == {
    "dcqcn": 3, "timely": 1
}

def fct(model, traffic, alg, load, metric):
    return float(
        DATA[model, traffic, alg, load][metric + "_mean"]
    )

def high_bulk_table(metric):
    return [
        [TRAFFIC_NAMES[traffic]] + [
            f"{fct('independent_dual_plane', traffic, alg, 'high_bulk', metric):,.2f}"
            for alg in ALGS
        ]
        for traffic in TRAFFIC
    ]

# A4 report with controlled page boundaries.

W, H = A4
MARGIN = 45
WIDTH = W - 2 * MARGIN

NAVY = colors.HexColor("#19324A")
TEAL = colors.HexColor("#137E73")
INK = colors.HexColor("#263747")
MUTED = colors.HexColor("#576879")

styles = {
    "title": ParagraphStyle(
        "title", fontName="Helvetica-Bold",
        fontSize=26, leading=31, textColor=NAVY
    ),
    "heading": ParagraphStyle(
        "heading", fontName="Helvetica-Bold",
        fontSize=19, leading=23, textColor=NAVY
    ),
    "subheading": ParagraphStyle(
        "subheading", fontName="Helvetica-Bold",
        fontSize=12, leading=15, textColor=TEAL
    ),
    "body": ParagraphStyle(
        "body", fontName="Helvetica",
        fontSize=10.5, leading=15, textColor=INK
    ),
    "caption": ParagraphStyle(
        "caption", fontName="Helvetica",
        fontSize=8.7, leading=12, textColor=MUTED
    ),
    "code": ParagraphStyle(
        "code", fontName="Courier",
        fontSize=8.2, leading=11.5, textColor=INK
    ),
    "cell": ParagraphStyle(
        "cell", fontName="Helvetica",
        fontSize=9, leading=12, textColor=INK
    ),
    "cell_number": ParagraphStyle(
        "cell_number", fontName="Helvetica",
        fontSize=9, leading=12, textColor=INK,
        alignment=TA_CENTER
    ),
    "cell_header": ParagraphStyle(
        "cell_header", fontName="Helvetica-Bold",
        fontSize=9, leading=12, textColor=colors.white
    )
}

AUTHOR = "Nabid Anzum"
TITLE = "Simulating Network Congestion"
UNIVERSITY = "North South University"
COURSE = "CSE 598"

class Report:
    def __init__(self, path, student_id=None):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(TITLE + " - Refined Research Report")
        self.c.setAuthor(AUTHOR)
        self.student_id = student_id
        self.number = 0
        self.y = 0

    def page(self, title):
        if self.number:
            self.c.showPage()

        self.number += 1

        self.c.setStrokeColor(TEAL)
        self.c.setLineWidth(2)
        self.c.line(MARGIN, H - 40, W - MARGIN, H - 40)

        self.c.setFillColor(MUTED)
        self.c.setFont("Helvetica", 8)
        self.c.drawString(
            MARGIN, H - 31,
            "CSE 598 | NETWORK CONGESTION RESEARCH"
        )

        self.c.setStrokeColor(colors.HexColor("#D6E0E5"))
        self.c.setLineWidth(.6)
        self.c.line(MARGIN, 43, W - MARGIN, 43)

        self.c.drawString(
            MARGIN, 29, AUTHOR + " | " + UNIVERSITY
        )

        self.c.drawRightString(
            W - MARGIN, 29, str(self.number)
        )

        self.y = H - 61

        self.p(title, "heading", gap=13)

    def p(self, text, style="body", gap=9):
        para = Paragraph(
            html.escape(str(text)).replace("\n", "<br/>"),
            styles[style]
        )

        _, height = para.wrap(WIDTH, 1000)

        assert self.y - height >= 58, (
            self.number, str(text)[:70], self.y, height
        )

        para.drawOn(self.c, MARGIN, self.y - height)
        self.y -= height + gap

    def table(self, header, data, fractions):
        cells = []

        cells.append([
            Paragraph(html.escape(str(v)), styles["cell_header"])
            for v in header
        ])

        for row in data:
            cells.append([
                Paragraph(
                    html.escape(str(v)),
                    styles["cell" if i == 0 else "cell_number"]
                )
                for i, v in enumerate(row)
            ])

        assert math.isclose(sum(fractions), 1)

        table = Table(
            cells,
            colWidths=[WIDTH * x for x in fractions]
        )

        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F1F5F7")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, -1), (-1, -1), .5,
             colors.HexColor("#D6E0E5"))
        ]))

        _, height = table.wrap(WIDTH, 1000)

        assert self.y - height >= 58, (
            "Table overflow", self.number
        )

        table.drawOn(
            self.c, MARGIN, self.y - height
        )

        self.y -= height + 12

    def figure(self, name, caption, max_height=330):
        info = figure_info[name]
        aspect = info["width"] / info["height"]

        width = min(WIDTH, max_height * aspect)
        height = width / aspect

        assert self.y - height >= 75

        self.c.drawImage(
            str(out / info["file"]),
            MARGIN + (WIDTH - width) / 2,
            self.y - height,
            width=width,
            height=height,
            preserveAspectRatio=True
        )

        self.y -= height + 6

        self.p(caption, "caption", gap=12)

    def save(self):
        self.c.save()

def make_report(path, student_id=None):
    r = Report(path, student_id)

    r.page("Research report")

    r.p(TITLE, "title", gap=10)

    r.p(
        "Comparison of DCQCN, TIMELY and HPCC "
        "using the ns-3 HPCC simulator",
        "subheading", gap=18
    )

    identity = AUTHOR + "\n" + COURSE + "\n" + UNIVERSITY

    if student_id:
        identity += "\nStudent ID: " + student_id

    r.p(identity, gap=22)

    r.p("Abstract", "subheading")

    r.p(
        "This study evaluates three congestion-control algorithms "
        "using a representative 16-host network and an independent "
        "dual-plane 64-logical-host network. The workloads include "
        "completion-dependent ring all-reduce, many-to-one and "
        "background traffic at two offered bulk-payload levels."
    )

    r.p(
        "Across 12 matched baseline scenarios, HPCC achieved "
        "the lowest mean run-level short-flow p95 FCT, mean "
        "queue occupancy and peak queue occupancy. DCQCN or "
        "TIMELY achieved lower overall tail completion times. "
        "No tested parameter change satisfied all tuning "
        "acceptance criteria on both evaluation loads."
    )

    r.table(
        ["Verification", "Result"],
        [
            ["Refined campaign", "258 cases"],
            ["Completed campaign flows", "77,834 / 77,834"],
            ["Supplemental clean replays", "279 / 279"],
            ["Exact supplemental file matches", "927 / 927"]
        ],
        [.67, .33]
    )

    r.p(
        "The NSU topology is a representative model, not a "
        "measurement-validated reproduction of the university cluster.",
        "caption"
    )

    r.page("1. Research question and scope")

    r.p("Research objective", "subheading")

    r.p(
        "Determine how DCQCN, TIMELY and HPCC respond to different "
        "network communication patterns, and identify congestion-control "
        "settings supported by repeatable simulation results."
    )

    r.p("Assignment coverage", "subheading")

    r.table(
        ["Requirement", "Implementation"],
        [
            ["NSU cluster model", "Representative 16-host proxy"],
            ["Larger multi-plane model", "Two isolated switching fabrics"],
            ["Three congestion algorithms", "DCQCN, TIMELY, HPCC"],
            ["Traffic patterns", "All-reduce, incast, background"],
            ["Parameter tuning", "ECN and additive increase"],
            ["Measurements", "FCT, queue bins, PFC pauses"],
            ["Reproducibility", "Pinned code, inputs and clean replay"]
        ],
        [.43, .57]
    )

    r.p("Research evolution", "subheading")

    r.p(
        "The original research used a shared-leaf Clos network and "
        "fixed-time all-reduce transfers. The refined campaign separates "
        "the two switching fabrics and introduces completion-dependent "
        "collective phases. Results from these models are kept separate "
        "because their topology and workload semantics differ."
    )

    r.p(
        "The original report and experiment archive are retained "
        "as historical research evidence."
    )

    r.page("2. Network models")

    r.table(
        ["Parameter", "NSU proxy", "Dual-plane"],
        [
            ["Logical hosts", "16", "64"],
            ["Network endpoints", "16", "128"],
            ["Independent fabrics", "1", "2"],
            ["Leaf switches", "4", "16"],
            ["Spine switches", "2", "8"],
            ["Links", "24", "192"],
            ["Monitored switch ports", "32", "256"],
            ["Link bandwidth", "100 Gbps", "100 Gbps"],
            ["Propagation delay", "1 us", "1 us"],
            ["Oversubscription", "2:1", "2:1 per plane"]
        ],
        [.44, .28, .28]
    )

    r.p("Dual-plane construction", "subheading")

    r.p(
        "Each logical host has one simulated network endpoint on "
        "each fabric. Each fabric contains 64 endpoints, eight leaf "
        "switches and four spine switches. There are no cross-plane "
        "links. Each flow is assigned to a single plane."
    )

    r.p(
        "The topology graph contains two connected components "
        "of 76 nodes each. Single-rail experiments verified that "
        "the unused fabric had zero sampled queue occupancy "
        "and no PFC events."
    )

    r.p(
        "The independent endpoint model does not represent shared "
        "host CPU, PCIe, NIC arbitration or adaptive rail scheduling.",
        "caption"
    )

    r.page("3. Congestion control and workloads")

    r.table(
        ["Method", "Primary congestion feedback"],
        [
            ["DCQCN [1]", "ECN marks and congestion notifications"],
            ["TIMELY [2]", "Round-trip delay and delay gradient"],
            ["HPCC [3]", "In-band switch telemetry and load estimates"]
        ],
        [.28, .72]
    )

    r.p("Synchronized ring all-reduce", "subheading")

    r.p(
        "Groups of eight ranks perform seven reduce-scatter and seven "
        "all-gather communication phases. Each rank sends a chunk to "
        "its ring successor in each phase. The next phase begins one "
        "simulated nanosecond after all eight previous transfers finish."
    )

    r.p(
        "Short chunks are 65,536 bytes. Bulk chunks are 262,144 bytes "
        "at nominal load and 393,216 bytes at high-bulk load. "
        "The dual-plane workload alternates rail assignments by rank "
        "and phase. This is a communication model, not tensor arithmetic."
    )

    r.p("Many-to-one and background traffic", "subheading")

    r.p(
        "Many-to-one traffic creates concurrent transfers from every "
        "other logical host to one receiver. Background traffic "
        "generates eight transfers per logical host with randomized "
        "destinations and arrival times."
    )

    r.p(
        "Logical flow identities, payloads and arrival times are "
        "preserved between matched algorithm comparisons. In the "
        "dual-plane model, short and bulk ordinary flows are assigned "
        "alternately to the two rails."
    )

    r.page("4. Experimental design and metrics")

    r.table(
        ["Campaign component", "Cases"],
        [
            ["Baseline: 2 models x 3 patterns x 3 algorithms x 3 seeds x 2 loads", "108"],
            ["Additional development tuning", "144"],
            ["Additional held-out evaluations", "6"],
            ["Total refined campaign", "258"]
        ],
        [.80, .20]
    )

    r.p(
        "Workload seeds 20261210 and 20261220 were used for "
        "parameter selection. Seed 20261230 was excluded from "
        "current tuning selection, although it was used in earlier "
        "feasibility experiments."
    )

    r.p("Measurement definitions", "subheading")

    r.p(
        "FCT is the time from flow start to completion. Short flows "
        "contain at most 65,536 payload bytes. The p95 uses the "
        "nearest-rank definition. Figures show means of per-run "
        "p95 values, not pooled-flow percentiles."
    )

    r.p(
        "Switch queues are sampled every 100 ns over a 3 ms "
        "monitoring window. Queue results use 1,000-byte histogram "
        "bins. Peak queue is the largest occupied bin. PFC counts "
        "represent recorded pause frames."
    )

    r.p(
        "Collective completion time is measured from a group's first "
        "phase release to completion of its final phase. The maximum "
        "collective time identifies the slowest group in a run."
    )

    r.p(
        "Error bars show the observed minimum and maximum across "
        "three workload seeds. They are not confidence intervals.",
        "caption"
    )

    r.page("5. Short-flow completion time")

    r.figure(
        "short-flow-fct",
        "Figure 1. Mean run-level short-flow p95 FCT. "
        "Error bars show min/max across three seeds. "
        "Each panel uses its own vertical scale."
    )

    r.p(
        "HPCC achieved the lowest short-flow p95 in all 12 matched "
        "baseline scenarios. Its advantage was especially pronounced "
        "in background traffic."
    )

    r.table(
        ["Dual-plane high bulk (us)", "DCQCN", "TIMELY", "HPCC"],
        high_bulk_table("short_fct_p95_us"),
        [.46, .18, .18, .18]
    )

    r.p(
        "Lower short-flow latency is valuable for latency-sensitive "
        "communication, but does not establish that the entire "
        "workload finishes sooner."
    )

    r.page("6. Overall flow completion time")

    r.figure(
        "overall-fct",
        "Figure 2. Mean run-level p95 over all flows, including "
        "bulk transfers. Lower is better; error bars are min/max."
    )

    r.p(
        "DCQCN achieved the lowest overall p95 in nine of the "
        "12 matched scenarios and TIMELY in the other three. "
        "HPCC did not win this metric in the evaluated baseline matrix."
    )

    r.table(
        ["Dual-plane high bulk (us)", "DCQCN", "TIMELY", "HPCC"],
        high_bulk_table("overall_fct_p95_us"),
        [.46, .18, .18, .18]
    )

    r.p(
        "The distinction between short-flow and all-flow performance "
        "is essential when selecting a congestion-control method."
    )

    r.page("7. Mean queue occupancy")

    r.figure(
        "mean-queue",
        "Figure 3. Mean sampled switch queue occupancy in "
        "1,000-byte histogram-bin units. Min/max across seeds."
    )

    r.p(
        "HPCC had the lowest mean queue occupancy in all "
        "12 matched scenarios, consistent with its more precise "
        "switch-feedback mechanism under these modeled conditions."
    )

    r.table(
        ["Dual-plane high bulk (kB bin)", "DCQCN", "TIMELY", "HPCC"],
        high_bulk_table("queue_mean_bin_kb"),
        [.46, .18, .18, .18]
    )

    r.p(
        "Queue means depend on the monitored time window and "
        "the number of sampled switch ports. Cross-topology "
        "comparisons should account for these differences."
    )

    r.page("8. Peak queue occupancy")

    r.figure(
        "peak-queue",
        "Figure 4. Mean run-level peak occupied queue bin. "
        "Error bars describe variability over the three seeds."
    )

    r.p(
        "HPCC also achieved the lowest peak queue metric in "
        "every matched baseline scenario. Many-to-one traffic "
        "produced the largest queues in the dual-plane baseline matrix."
    )

    r.table(
        ["Dual-plane high bulk (kB bin)", "DCQCN", "TIMELY", "HPCC"],
        high_bulk_table("queue_peak_bin_kb"),
        [.46, .18, .18, .18]
    )

    r.p(
        "Histogram bins provide quantized queue measurements; "
        "they should not be interpreted as exact byte-level maxima.",
        "caption"
    )

    r.page("9. PFC and traffic distribution")

    r.figure(
        "pfc-pauses",
        "Figure 5. Supplemental single-seed incast feasibility "
        "test, comparing one active rail with balanced rails.",
        max_height=270
    )

    r.table(
        ["Algorithm", "Single rail pauses", "Balanced rail pauses"],
        [
            [alg.upper()] + [
                next(
                    row["pfc_pause_frames"] for row in dual
                    if row["algorithm"] == alg
                    and row["profile"] == profile
                )
                for profile in ("single_rail", "balanced_rails")
            ]
            for alg in ALGS
        ],
        [.32, .34, .34]
    )

    r.p(
        "All 258 refined campaign cases recorded zero PFC pause "
        "frames. This includes the balanced dual-plane cases and "
        "the smaller representative NSU cases."
    )

    r.p(
        "The feasibility results show that distributing traffic "
        "across independent rails can reduce congestion in this "
        "model. Balanced rails provide greater aggregate available "
        "capacity, so the improvement is not solely attributable "
        "to a congestion-control algorithm."
    )

    r.p(
        "Zero recorded pauses is not a guarantee of pause-free "
        "operation in other workloads or physical networks.",
        "caption"
    )

    r.page("10. Collective synchronization")

    r.figure(
        "collective-completion",
        "Figure 6. Mean run-level maximum synchronized collective "
        "completion time. Error bars show observed min/max.",
        max_height=265
    )

    r.table(
        ["Network and load", "DCQCN", "TIMELY", "HPCC"],
        [
            [
                ("NSU" if model == "nsu_proxy" else "Dual-plane")
                + " / " + ("nominal" if load == "nominal" else "high")
            ] + [
                f"{fct(model, 'all_reduce', alg, load, 'collective_max_us'):,.2f}"
                for alg in ALGS
            ]
            for model in MODELS
            for load in LOADS
        ],
        [.46, .18, .18, .18]
    )

    r.p(
        "DCQCN achieved the lowest maximum collective completion "
        "time in three of the four baseline conditions. TIMELY "
        "won the high-bulk dual-plane condition."
    )

    r.p(
        "The independent audit verified 5,460 inter-phase "
        "dependencies across the refined campaign, with zero "
        "synchronized overlaps. HPCC's short-flow advantage did "
        "not translate to faster completion of the slowest group."
    )

    r.page("11. Parameter tuning and recommendations")

    r.figure(
        "heldout-tuning",
        "Figure 7. Held-out improvement relative to baseline. "
        "Negative values indicate worse short-flow p95.",
        max_height=255
    )

    r.table(
        ["Baseline setting", "DCQCN", "TIMELY", "HPCC"],
        [
            ["ECN Kmin", "400", "400", "400"],
            ["ECN Kmax", "1600", "1600", "1600"],
            ["RATE_AI (Mb/s)", "20", "100", "40"],
            ["RATE_HAI (Mb/s)", "200", "500", "40"]
        ],
        [.46, .18, .18, .18]
    )

    r.p(
        "ECN thresholds and both rate-increase parameters were "
        "individually scaled by 0.5 or 2. Candidate selection "
        "required at least 1% mean development short-flow gain."
    )

    r.p(
        "Each development and evaluation case also had to preserve "
        "completion, avoid increased PFC pauses, and keep overall "
        "p95, peak queue and applicable maximum collective time "
        "within 110% of baseline. Changed candidates needed at least "
        "1% short-flow improvement at both evaluation loads."
    )

    r.p(
        "No changed candidate passed every criterion. Retain "
        "baseline settings for all 18 refined combinations.",
        "subheading"
    )

    r.page("12. Reproducibility and research evidence")

    r.table(
        ["Verification item", "Outcome"],
        [
            ["Refined campaign audit", "258 / 258"],
            ["Completed campaign flows", "77,834"],
            ["Sampled queue observations", "1,107,876,928"],
            ["Collective dependencies", "5,460"],
            ["Baseline aggregates", "36 / 36"],
            ["Tuning decisions", "18 / 18"],
            ["Supplemental clean replay cases", "279 / 279"],
            ["Exact FCT, queue and PFC files", "837 / 837"],
            ["Exact collective-event logs", "90 / 90"]
        ],
        [.70, .30]
    )

    r.p(
        "The full project records 1,146 successful simulator "
        "executions, including repeated experiments, functional "
        "tests and reproduction runs. These are not 1,146 "
        "independent statistical samples."
    )

    r.p(
        "The original campaign reproduced 867 raw measurement "
        "files exactly. The supplemental reproduction added "
        "927 exact reference comparisons using a fresh build "
        "of the corrected simulator."
    )

    r.p("Research package", "subheading")

    r.p(
        "The repository contains pinned source code, a project-local "
        "toolchain specification, original and refined experiment "
        "inputs, automation scripts, raw results, audit scripts, "
        "replay tools, and SHA256 manifests."
    )

    r.p(
        "Reproduction was performed on the existing Linux VPS. "
        "Independent reproduction on another physical machine "
        "has not been established."
    )

    r.page("13. Limitations and conclusion")

    r.p("Scientific limitations", "subheading")

    r.p(
        "Actual NSU cluster specifications and Project 6 RoCEv2 "
        "measurements were unavailable. The NSU model uses assumed "
        "100 Gbps links and 1 us propagation delay."
    )

    r.p(
        "The dual-plane model contains separate network endpoints, "
        "static rail allocation and idealized host-side computation. "
        "The collective scheduler represents communication barriers "
        "rather than numerical tensor reduction or a specific "
        "MPI/NCCL implementation."
    )

    r.p(
        "The study uses three workload seeds and two payload-load "
        "levels. Findings are descriptive rather than claims of "
        "statistical significance or physical-network generalization."
    )

    r.p(
        "Historical and refined experiments have different topology "
        "and workload semantics. The original shared-leaf incast "
        "ECN recommendation must not be transferred automatically "
        "to the new independent dual-plane network."
    )

    r.p("Conclusion", "subheading")

    r.p(
        "HPCC is the preferred baseline candidate for short-flow "
        "latency and queue occupancy in the tested models. "
        "DCQCN and TIMELY remain competitive for overall tail "
        "latency and collective completion. Retain the tested "
        "baseline parameter values for the refined scenarios."
    )

    r.p(
        "Future work should calibrate the NSU model using actual "
        "cluster measurements, investigate shared host bottlenecks "
        "and evaluate additional traffic distributions and "
        "parameter ranges."
    )

    r.page("14. References and submission guide")

    r.p(
        "[1] Y. Zhu et al. Congestion Control for Large-Scale "
        "RDMA Deployments. ACM SIGCOMM, 2015.\n"
        "https://doi.org/10.1145/2785956.2787484"
    )

    r.p(
        "[2] R. Mittal et al. TIMELY: RTT-based Congestion Control "
        "for the Datacenter. ACM SIGCOMM, 2015.\n"
        "https://doi.org/10.1145/2785956.2787510"
    )

    r.p(
        "[3] Y. Li et al. HPCC: High Precision Congestion Control. "
        "ACM SIGCOMM, 2019.\n"
        "https://doi.org/10.1145/3341302.3342085"
    )

    r.p(
        "[4] Alibaba Education. High-Precision-Congestion-Control "
        "simulator source.\n"
        "https://github.com/alibaba-edu/"
        "High-Precision-Congestion-Control"
    )

    r.p(
        "Pinned upstream commit:\n"
        "9f4be2a9ead8a90e8bf732c66bd758c00e58e5be",
        "caption"
    )

    r.p("Project repository", "subheading")

    r.p(
        "https://github.com/nabid-anzum/"
        "network-congestion-simulation"
    )

    r.p(
        "Refined experimental evidence: refined/evidence/campaign/"
        "\nIndependent audit: refined/audit/"
        "\nClean reproduction: refined/reproduction/"
        "\nSimulation instructions: refined/README.md"
    )

    r.p(
        "This report refers to the planned final supplemental "
        "repository layout. The historical publication is preserved.",
        "caption"
    )

    assert r.number == 15

    r.save()

    return r.number

student_id = (
    private / "student-id.txt"
).read_text().strip()

assert student_id.isdigit()
assert len(student_id) == 10

public_pages = make_report(
    out / "research-report.pdf"
)

private_pages = make_report(
    private / "research-report.pdf",
    student_id
)

assert public_pages == private_pages == 15

# Shared presentation content. No private student ID.

slides = [
    {
        "title": TITLE,
        "subtitle": "DCQCN, TIMELY and HPCC in ns-3",
        "items": [
            AUTHOR,
            COURSE + " | " + UNIVERSITY,
            "Refined simulation and reproducibility study"
        ]
    },
    {
        "title": "Research objectives",
        "items": [
            "Compare three congestion-control algorithms.",
            "Model a representative NSU cluster and a larger dual-plane network.",
            "Measure short-flow FCT, queue occupancy and PFC pauses.",
            "Evaluate ECN and sender rate-increase settings."
        ]
    },
    {
        "title": "Two network models",
        "items": [
            "NSU proxy: 16 hosts, 4 leaves, 2 spines.",
            "Dual-plane: 64 logical hosts, 128 endpoints, 24 switches.",
            "Two isolated switching fabrics with static rail assignment.",
            "100 Gbps links, 1 us delay and 2:1 oversubscription per fabric."
        ]
    },
    {
        "title": "Congestion control and traffic",
        "items": [
            "DCQCN uses ECN feedback.",
            "TIMELY uses round-trip delay.",
            "HPCC uses in-band switch telemetry.",
            "Workloads: synchronized all-reduce, incast and background."
        ],
        "sources": [
            "https://doi.org/10.1145/2785956.2787484",
            "https://doi.org/10.1145/2785956.2787510",
            "https://doi.org/10.1145/3341302.3342085"
        ]
    },
    {
        "title": "Dependency-aware all-reduce",
        "items": [
            "Eight ranks per group; 14 communication phases.",
            "Seven reduce-scatter and seven all-gather phases.",
            "Each next phase waits for all eight transfers to complete.",
            "5,460 campaign phase dependencies independently verified."
        ]
    },
    {
        "title": "Experimental design",
        "items": [
            "108 baseline cases across two networks and three workloads.",
            "144 additional development tuning cases.",
            "6 additional held-out tuning evaluations.",
            "77,834 completed flows across all 258 campaign cases."
        ]
    },
    {
        "title": "Short-flow completion time",
        "figure": "short-flow-fct",
        "takeaway": "HPCC wins short-flow p95 in 12 of 12 matched baseline scenarios."
    },
    {
        "title": "Overall tail completion time",
        "figure": "overall-fct",
        "takeaway": "DCQCN wins 9 scenarios; TIMELY wins 3."
    },
    {
        "title": "Mean queue occupancy",
        "figure": "mean-queue",
        "takeaway": "HPCC has the lowest mean queue metric in all 12 scenarios."
    },
    {
        "title": "Peak queue occupancy",
        "figure": "peak-queue",
        "takeaway": "HPCC has the lowest peak queue metric in all 12 scenarios."
    },
    {
        "title": "PFC and rail distribution",
        "figure": "pfc-pauses",
        "takeaway": "All 258 refined cases recorded zero pauses; this figure is a separate feasibility test."
    },
    {
        "title": "Collective completion time",
        "figure": "collective-completion",
        "takeaway": "DCQCN wins three conditions; TIMELY wins the high-bulk dual-plane condition."
    },
    {
        "title": "Held-out tuning results",
        "figure": "heldout-tuning",
        "takeaway": "None of the three changed candidates satisfied every acceptance criterion."
    },
    {
        "title": "Recommended baseline parameters",
        "items": [
            "ECN Kmin / Kmax: 400 / 1600.",
            "DCQCN RATE_AI / RATE_HAI: 20 / 200 Mb/s.",
            "TIMELY RATE_AI / RATE_HAI: 100 / 500 Mb/s.",
            "HPCC RATE_AI / RATE_HAI: 40 / 40 Mb/s."
        ]
    },
    {
        "title": "Reproducibility",
        "items": [
            "1,146 successful executions, including repeats and tests.",
            "258 refined cases independently audited.",
            "279 supplemental clean-build replay cases.",
            "927 exact supplemental measurement and event file matches."
        ]
    },
    {
        "title": "Limitations",
        "items": [
            "Actual NSU hardware and Project 6 measurements unavailable.",
            "Static rail allocation; no shared host resource model.",
            "Communication-only all-reduce; no numerical tensor reduction.",
            "Three-seed descriptive evidence; external-machine replay untested."
        ]
    },
    {
        "title": "Conclusion",
        "items": [
            "HPCC leads for short-flow latency and queue occupancy.",
            "DCQCN and TIMELY lead for overall tail latency.",
            "Retain baseline settings for all refined scenarios.",
            "Source, results and reproduction: github.com/nabid-anzum/network-congestion-simulation"
        ],
        "sources": [
            "https://github.com/alibaba-edu/High-Precision-Congestion-Control"
        ]
    }
]

assert len(slides) == 17

(out / "presentation-content.json").write_text(
    json.dumps({
        "author": AUTHOR,
        "title": TITLE,
        "figures": figure_info,
        "slides": slides
    }, indent=2) + "\n"
)

(out / "figure-index.json").write_text(
    json.dumps(figure_info, indent=2) + "\n"
)

print("Verified research source aggregates: 36")
print("Generated figures: 7 PNG and 7 SVG")
print("Public report pages:", public_pages)
print("Private report pages:", private_pages)
print("Presentation content slides:", len(slides))
print("RESEARCH FIGURES AND REPORTS GENERATED")
