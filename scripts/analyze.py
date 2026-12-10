#!/usr/bin/env python3

import argparse
import csv
import json
import math
import statistics
import xml.etree.ElementTree as ET

from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]

MODELS = ("nsu_proxy", "multi_plane")
TRAFFIC = ("all_reduce", "many_to_one", "background")
ALGORITHMS = ("dcqcn", "timely", "hpcc")
LOADS = ("nominal", "high_bulk")

TRAIN = ("20261210", "20261220")
HOLDOUT = "20261230"

PROFILES = (
    "ecn_half", "ecn_double",
    "ai_half", "ai_double",
)

LABELS = {
    "nsu_proxy": "NSU proxy",
    "multi_plane": "Larger fabric",
    "all_reduce": "Ring approximation",
    "many_to_one": "Incast",
    "background": "Background",
    "nominal": "Nominal load",
    "high_bulk": "Higher bulk load",
    "ecn_half": "ECN half",
    "ecn_double": "ECN double",
    "ai_half": "AI half",
    "ai_double": "AI double",
}

COLORS = {
    "dcqcn": "#2166AC",
    "timely": "#D98C10",
    "hpcc": "#168579",
}

FIELDS = (
    "short_fct_mean_us",
    "short_fct_p95_us",
    "short_fct_p99_us",
    "fct_mean_us",
    "fct_p50_us",
    "fct_p95_us",
    "fct_p99_us",
    "mean_slowdown",
    "queue_mean_bin_kb",
    "queue_p95_bin_kb",
    "queue_max_bin_kb",
    "pfc_pause_frames",
    "pfc_resume_frames",
)


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    assert rows

    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def scenario(row):
    return (
        row["topology"],
        row["traffic"],
        row["algorithm"],
    )


def identity(row):
    return scenario(row) + (
        row["trial_seed"],
        row["load"],
        row["profile"],
    )


def num(row, field):
    value = float(row[field])
    assert math.isfinite(value)
    return value


def improvement(old, new):
    assert old > 0
    return 100 * (old - new) / old


def aggregate(baseline):
    groups = defaultdict(list)

    for row in baseline:
        groups[scenario(row) + (row["load"],)].append(row)

    assert len(groups) == 36
    output = []

    for key, rows in sorted(groups.items()):
        assert len(rows) == 3

        assert {r["trial_seed"] for r in rows} == {
            *TRAIN, HOLDOUT
        }

        result = dict(zip(
            ("topology", "traffic", "algorithm", "load"),
            key
        ))

        result["trials"] = len(rows)

        for field in FIELDS:
            values = [num(r, field) for r in rows]

            result[field + "_mean"] = statistics.mean(values)
            result[field + "_sd"] = statistics.stdev(values)
            result[field + "_min"] = min(values)
            result[field + "_max"] = max(values)

        for field in (
            "offered_flows", "completed_flows",
            "unfinished_flows", "pfc_pause_frames",
            "pfc_resume_frames",
        ):
            result[field + "_total"] = sum(
                int(r[field]) for r in rows
            )

        output.append(result)

    return output


def rank_metrics(aggregates):
    groups = defaultdict(list)

    for row in aggregates:
        key = (
            row["topology"],
            row["traffic"],
            row["load"],
        )

        groups[key].append(row)

    fields = (
        "short_fct_p95_us_mean",
        "fct_p95_us_mean",
        "queue_mean_bin_kb_mean",
        "queue_max_bin_kb_mean",
        "pfc_pause_frames_total",
    )

    output = []

    for key, rows in sorted(groups.items()):
        assert len(rows) == 3

        for field in fields:
            best = min(r[field] for r in rows)

            winners = sorted(
                r["algorithm"] for r in rows
                if math.isclose(
                    r[field], best,
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                )
            )

            output.append({
                "topology": key[0],
                "traffic": key[1],
                "load": key[2],
                "metric": field,
                "best_algorithms": ",".join(winners),
                "best_value": best,
            })

    return output


def tuning_effects(index):
    output = []

    for model in MODELS:
        for traffic in TRAFFIC:
            for algorithm in ALGORITHMS:
                key = (model, traffic, algorithm)

                for profile in PROFILES:
                    short = []
                    overall = []
                    queue = []
                    pauses = []

                    for seed in TRAIN:
                        baseline = index[
                            key + (seed, "nominal", "baseline")
                        ]

                        tuned = index[
                            key + (seed, "nominal", profile)
                        ]

                        assert baseline["traffic_sha256"] == tuned["traffic_sha256"]
                        assert baseline["topology_sha256"] == tuned["topology_sha256"]

                        for field, values in (
                            ("short_fct_p95_us", short),
                            ("fct_p95_us", overall),
                            ("queue_max_bin_kb", queue),
                        ):
                            values.append(improvement(
                                num(baseline, field),
                                num(tuned, field),
                            ))

                        pauses.append(
                            int(tuned["pfc_pause_frames"])
                            - int(baseline["pfc_pause_frames"])
                        )

                    output.append({
                        "topology": model,
                        "traffic": traffic,
                        "algorithm": algorithm,
                        "profile": profile,
                        "training_trials": 2,
                        "mean_short_p95_improvement_pct": statistics.mean(short),
                        "mean_overall_p95_improvement_pct": statistics.mean(overall),
                        "mean_peak_queue_improvement_pct": statistics.mean(queue),
                        "total_pfc_pause_change": sum(pauses),
                    })

    assert len(output) == 72
    return output


def heldout_analysis(index, selections):
    details = []
    recommendations = []

    for selection in selections:
        key = scenario(selection)
        profile = selection["selected_profile"]

        changes = {}
        valid = True

        for load in LOADS:
            old = index[key + (HOLDOUT, load, "baseline")]
            new = index[key + (HOLDOUT, load, profile)]

            assert old["traffic_sha256"] == new["traffic_sha256"]
            assert old["topology_sha256"] == new["topology_sha256"]

            short = improvement(
                num(old, "short_fct_p95_us"),
                num(new, "short_fct_p95_us"),
            )

            overall = improvement(
                num(old, "fct_p95_us"),
                num(new, "fct_p95_us"),
            )

            queue = improvement(
                num(old, "queue_max_bin_kb"),
                num(new, "queue_max_bin_kb"),
            )

            guardrail = (
                int(new["unfinished_flows"]) == 0
                and int(new["completed_after_queue_window"]) == 0
                and overall >= -10.0
                and queue >= -10.0
                and int(new["pfc_pause_frames"]) <= int(old["pfc_pause_frames"])
                and selection["selection_status"] == "eligible_candidate"
            )

            valid = valid and guardrail
            changes[load] = short

            details.append({
                "topology": key[0],
                "traffic": key[1],
                "algorithm": key[2],
                "load": load,
                "selected_profile": profile,
                "baseline_short_p95_us": num(old, "short_fct_p95_us"),
                "selected_short_p95_us": num(new, "short_fct_p95_us"),
                "short_p95_improvement_pct": short,
                "overall_p95_improvement_pct": overall,
                "peak_queue_improvement_pct": queue,
                "baseline_pfc_pauses": int(old["pfc_pause_frames"]),
                "selected_pfc_pauses": int(new["pfc_pause_frames"]),
                "guardrails_passed": guardrail,
            })

        if profile == "baseline":
            decision = "retain_baseline"
        elif valid and min(changes.values()) >= 1.0:
            decision = "candidate_supported_exploratory"
        else:
            decision = "retain_baseline_insufficient_generalization"

        recommendations.append({
            "topology": key[0],
            "traffic": key[1],
            "algorithm": key[2],
            "development_selected_profile": profile,
            "nominal_improvement_pct": changes["nominal"],
            "high_bulk_improvement_pct": changes["high_bulk"],
            "heldout_guardrails_passed": valid,
            "decision": decision,
        })

    assert len(details) == 36
    assert len(recommendations) == 18

    return details, recommendations


def text(x, y, value, size=14, anchor="start", bold=False):
    weight = 700 if bold else 400

    return (
        f'<text x="{x}" y="{y}" font-size="{size}" '
        f'text-anchor="{anchor}" font-weight="{weight}" '
        f'fill="#243247">{escape(str(value))}</text>'
    )


def rectangle(x, y, w, h, color):
    assert w >= 0 and h >= 0

    return (
        f'<rect x="{x}" y="{y}" width="{w}" '
        f'height="{h}" fill="{color}"/>'
    )


def line(x1, y1, x2, y2, color="#D9E0E8"):
    return (
        f'<line x1="{x1}" y1="{y1}" '
        f'x2="{x2}" y2="{y2}" stroke="{color}"/>'
    )


def svg_start(width, height, title, subtitle):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        rectangle(0, 0, width, height, "white"),
        '<g font-family="Arial,Helvetica,sans-serif">',
        text(width / 2, 37, title, 25, "middle", True),
        text(width / 2, 65, subtitle, 14, "middle"),
    ]


def svg_save(path, parts):
    parts.append("</g></svg>")

    path.write_text("\n".join(parts) + "\n")

    assert ET.parse(path).getroot().tag.endswith("svg")


def baseline_plot(rows, field, title, unit, path, total=False):
    lookup = {
        scenario(r) + (r["load"],): r
        for r in rows
    }

    value_key = field + ("_total" if total else "_mean")
    error_key = field + "_sd"

    maximum = max(
        r[value_key] + (0 if total else r[error_key])
        for r in rows
    )

    rough = max(maximum / 4, 0.01)
    power = 10 ** math.floor(math.log10(rough))

    step = next(
        m * power for m in (1, 2, 2.5, 5, 10)
        if m * power >= rough
    )

    ymax = 4 * step

    parts = svg_start(1240, 850, title, unit)

    for i, algorithm in enumerate(ALGORITHMS):
        x = 410 + i * 150

        parts.append(rectangle(x, 85, 18, 18, COLORS[algorithm]))
        parts.append(text(x + 25, 99, algorithm.upper()))

    for mi, model in enumerate(MODELS):
        for li, load in enumerate(LOADS):
            x = 90 + li * 610
            y = 150 + mi * 320
            w, h = 470, 220

            parts.append(text(
                x + w / 2, y - 15,
                LABELS[model] + " / " + LABELS[load],
                17, "middle", True
            ))

            for tick in range(5):
                value = ymax * tick / 4
                yy = y + h - h * tick / 4

                parts.append(line(x, yy, x + w, yy))

                parts.append(text(
                    x - 8, yy + 4,
                    f"{value:,.2f}".rstrip("0").rstrip("."),
                    12, "end"
                ))

            for pi, traffic in enumerate(TRAFFIC):
                center = x + (pi + 0.5) * w / 3

                parts.append(text(
                    center, y + h + 24,
                    LABELS[traffic], 12, "middle"
                ))

                for ai, algorithm in enumerate(ALGORITHMS):
                    row = lookup[(model, traffic, algorithm, load)]

                    value = row[value_key]
                    error = 0 if total else row[error_key]

                    bx = center + (ai - 1) * 36 - 14
                    bh = h * value / ymax

                    parts.append(rectangle(
                        bx, y + h - bh,
                        28, bh, COLORS[algorithm]
                    ))

                    if error > 0:
                        mid = bx + 14
                        top = y + h - h * (value + error) / ymax
                        bottom = y + h - h * max(0, value - error) / ymax

                        parts.append(line(mid, top, mid, bottom, "#243247"))
                        parts.append(line(mid - 5, top, mid + 5, top, "#243247"))
                        parts.append(line(mid - 5, bottom, mid + 5, bottom, "#243247"))

                    if value == 0:
                        parts.append(text(
                            bx + 14, y + h - 4, "0", 10, "middle"
                        ))

    footer = (
        "Totals across three workload seeds."
        if total else
        "Means across three workload seeds; error bars show sample SD."
    )

    parts.append(text(620, 800, footer, 14, "middle"))
    parts.append(text(
        620, 826,
        "Provisional simulated topologies. Lower is better.",
        13, "middle"
    ))

    svg_save(path, parts)


def tuning_plot(rows, path):
    lookup = {
        scenario(r) + (r["profile"],): r
        for r in rows
    }

    parts = svg_start(
        1120, 910,
        "Parameter sensitivity",
        "Mean paired short-flow p95 improvement (%) across two development seeds"
    )

    for j, profile in enumerate(PROFILES):
        parts.append(text(
            550 + j * 145, 108,
            LABELS[profile], 15, "middle", True
        ))

    i = 0

    for model in MODELS:
        for traffic in TRAFFIC:
            for algorithm in ALGORITHMS:
                y = 130 + i * 39

                label = (
                    LABELS[model] + " / "
                    + LABELS[traffic] + " / "
                    + algorithm.upper()
                )

                parts.append(text(30, y + 22, label, 13))

                for j, profile in enumerate(PROFILES):
                    row = lookup[(model, traffic, algorithm, profile)]

                    value = row["mean_short_p95_improvement_pct"]

                    if value > 5:
                        color = "#91D5BC"
                    elif value > 0.01:
                        color = "#D8F0E7"
                    elif value < -5:
                        color = "#F4B0A5"
                    elif value < -0.01:
                        color = "#FCE0DB"
                    else:
                        color = "#EDF0F4"

                    x = 485 + j * 145

                    parts.append(rectangle(x, y, 130, 33, color))
                    parts.append(text(
                        x + 65, y + 22,
                        f"{value:+.2f}%", 13, "middle"
                    ))

                i += 1

    parts.append(text(
        560, 865,
        "Positive = lower latency; negative = higher latency.",
        14, "middle"
    ))

    parts.append(text(
        560, 888,
        "Development results only; other metric guardrails are not shown.",
        13, "middle"
    ))

    svg_save(path, parts)


def heldout_plot(rows, path):
    changed = [
        r for r in rows
        if r["development_selected_profile"] != "baseline"
    ]

    height = 190 + 60 * len(changed)

    parts = svg_start(
        1240, height,
        "Held-out tuning performance",
        "Short-flow p95 improvement relative to baseline (%)"
    )

    parts.append(rectangle(480, 83, 16, 16, "#2166AC"))
    parts.append(text(503, 96, "Nominal load"))

    parts.append(rectangle(650, 83, 16, 16, "#168579"))
    parts.append(text(673, 96, "Higher bulk load"))

    magnitude = max(
        [1.0] + [
            abs(r[k]) for r in changed
            for k in ("nominal_improvement_pct", "high_bulk_improvement_pct")
        ]
    )

    zero = 770
    span = 245

    parts.append(line(zero, 120, zero, height - 65, "#64748B"))

    for i, row in enumerate(changed):
        y = 125 + 60 * i

        label = (
            LABELS[row["topology"]] + " / "
            + LABELS[row["traffic"]] + " / "
            + row["algorithm"].upper()
        )

        parts.append(text(30, y + 16, label, 13, bold=True))

        parts.append(text(
            30, y + 36,
            LABELS[row["development_selected_profile"]],
            12
        ))

        for j, field in enumerate((
            "nominal_improvement_pct",
            "high_bulk_improvement_pct",
        )):
            value = row[field]
            bw = span * abs(value) / magnitude
            bx = zero - bw if value < 0 else zero

            color = "#2166AC" if j == 0 else "#168579"

            yy = y + 4 + j * 21

            parts.append(rectangle(bx, yy, bw, 15, color))

            parts.append(text(
                1050, yy + 12,
                f"{value:+.2f}%", 13
            ))

    parts.append(text(
        620, height - 35,
        "Positive values indicate improvement. One held-out workload seed.",
        13, "middle"
    ))

    svg_save(path, parts)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--evidence", type=Path,
        default=ROOT / "evidence"
    )

    parser.add_argument("--out", type=Path, required=True)

    args = parser.parse_args()

    source = args.evidence.resolve() / "sweep-v1"
    out = args.out.resolve()

    out.mkdir(exist_ok=False)

    tables = out / "tables"
    figures = out / "figures"

    tables.mkdir()
    figures.mkdir()

    raw = read_csv(source / "summary.csv")
    baseline = read_csv(source / "baseline-summary.csv")
    selections = read_csv(source / "selections.csv")

    assert len(raw) == 268
    assert len(baseline) == 108
    assert len(selections) == 18

    index = {identity(r): r for r in raw}

    assert len(index) == 268

    assert len({
        scenario(r) for r in selections
    }) == 18

    assert sum(int(r["completed_flows"]) for r in raw) == 83016

    assert all(
        int(r["unfinished_flows"]) == 0
        and int(r["completed_after_queue_window"]) == 0
        for r in raw
    )

    assert {identity(r) for r in baseline} == {
        identity(r) for r in raw
        if r["profile"] == "baseline"
    }

    assert all(index[identity(r)] == r for r in baseline)

    aggregates = aggregate(baseline)
    rankings = rank_metrics(aggregates)
    sensitivity = tuning_effects(index)

    heldout, recommendations = heldout_analysis(index, selections)

    write_csv(tables / "baseline-aggregates.csv", aggregates)
    write_csv(tables / "metric-rankings.csv", rankings)
    write_csv(tables / "parameter-sensitivity.csv", sensitivity)
    write_csv(tables / "heldout-effects.csv", heldout)
    write_csv(tables / "recommendations.csv", recommendations)

    plots = (
        ("short_fct_p95_us", "Short-flow p95 completion time", "Microseconds", "short-flow-p95.svg", False),
        ("fct_p95_us", "Overall p95 completion time", "Microseconds", "overall-fct-p95.svg", False),
        ("queue_mean_bin_kb", "Mean sampled queue occupancy", "1,000-byte histogram bins", "mean-queue.svg", False),
        ("queue_max_bin_kb", "Peak sampled queue occupancy", "1,000-byte histogram bins", "peak-queue.svg", False),
        ("pfc_pause_frames", "Received PFC pause frames", "Frame count", "pfc-pauses.svg", True),
    )

    for field, title, unit, filename, total in plots:
        baseline_plot(
            aggregates, field, title,
            unit, figures / filename, total
        )

    tuning_plot(sensitivity, figures / "parameter-sensitivity.svg")
    heldout_plot(recommendations, figures / "heldout-effects.svg")

    supported = [
        r for r in recommendations
        if r["decision"] == "candidate_supported_exploratory"
    ]

    wins = Counter()

    for row in rankings:
        wins[
            row["metric"] + ":" + row["best_algorithms"]
        ] += 1

    report = {
        "baseline_runs": len(baseline),
        "sweep_runs": len(raw),
        "baseline_aggregate_rows": len(aggregates),
        "parameter_sensitivity_rows": len(sensitivity),
        "heldout_comparison_rows": len(heldout),
        "recommendation_rows": len(recommendations),
        "figures_generated": 7,
        "ranking_counts": dict(sorted(wins.items())),
        "supported_nonbaseline_candidates": supported,
        "statistical_scope": "descriptive, three workload seeds",
        "recommendation_scope": "exploratory post-hoc rule",
        "status": "PASSED",
    }

    (out / "analysis-summary.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )

    findings = [
        "# Research findings",
        "",
        "Derived from the verified simulator measurements.",
        "",
        "## Baseline comparison",
        "",
        "FCT entries are means of run-level p95 statistics.",
        "Peak queues are means of observed maximum histogram bins.",
        "PFC entries are totals over three workload seeds.",
        "",
        "| Model | Traffic | Load | Algorithm | Short p95 (us) | Overall p95 (us) | Peak queue (kB bin) | PFC pauses |",
        "|---|---|---|---|---:|---:|---:|---:|",
    ]

    for r in aggregates:
        findings.append(
            f'| {r["topology"]} | {r["traffic"]} | {r["load"]} | '
            f'{r["algorithm"].upper()} | '
            f'{r["short_fct_p95_us_mean"]:.3f} | '
            f'{r["fct_p95_us_mean"]:.3f} | '
            f'{r["queue_max_bin_kb_mean"]:.3f} | '
            f'{r["pfc_pause_frames_total"]} |'
        )

    findings += [
        "",
        "## Held-out parameter evaluation",
        "",
        "All development-selected settings are retained in the tables.",
        "An exploratory recommendation requires at least 1% short-flow",
        "p95 improvement at both held-out load levels and compliance",
        "with the completion, queue, overall FCT and PFC guardrails.",
        "This post-hoc recommendation rule is not independent confirmation.",
        "",
        "| Model | Traffic | Algorithm | Selected profile | Nominal improvement | Higher-load improvement | Decision |",
        "|---|---|---|---|---:|---:|---|",
    ]

    for r in recommendations:
        findings.append(
            f'| {r["topology"]} | {r["traffic"]} | '
            f'{r["algorithm"]} | {r["development_selected_profile"]} | '
            f'{r["nominal_improvement_pct"]:.2f}% | '
            f'{r["high_bulk_improvement_pct"]:.2f}% | '
            f'{r["decision"]} |'
        )

    findings += [
        "",
        "## Limitations",
        "",
        "- The NSU topology and link values are provisional assumptions.",
        "- Project 6 RoCEv2 measurements were unavailable.",
        "- The larger network uses shared leaves and two spine groups.",
        "- Ring traffic is an open-loop all-reduce approximation.",
        "- Only three workload seeds were evaluated.",
        "- Error bars are sample SD, not confidence intervals.",
        "- Results do not establish statistical significance.",
        "- Queue occupancy is sampled and histogram-based.",
        "- PFC frame counts do not measure pause duration.",
        "- Parameter recommendations are scenario-specific and exploratory.",
        "",
    ]

    (out / "findings.md").write_text("\n".join(findings))

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
