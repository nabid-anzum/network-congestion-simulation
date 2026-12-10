const fs = require("fs");
const path = require("path");
const PptxGenJS = require("pptxgenjs");

const out = process.argv[2];
const data = JSON.parse(fs.readFileSync(path.join(out, "report-data.json")));

const pptx = new PptxGenJS();
pptx.layout = "LAYOUT_WIDE";
pptx.subject = "MSc network congestion research";
pptx.title = "Simulating Network Congestion";
pptx.company = "North South University";
pptx.author = "Nabid Anzum";
pptx.lang = "en-US";

const W = 40 / 3;
const H = 7.5;
const navy = "17324D";
const gray = "475569";
const teal = "168579";

const repository =
  "https://github.com/nabid-anzum/network-congestion-simulation";

const refs = [
  "https://doi.org/10.1145/2785956.2787484",
  "https://doi.org/10.1145/2785956.2787510",
  "https://doi.org/10.1145/3341302.3342085"
];

function text(slide, value, x, y, w, h, size, options = {}) {
  if (x < 0 || y < 0 || x + w > W + 0.001 || y + h > H + 0.001)
    throw new Error("Text box outside slide bounds");

  slide.addText(value, {
    x, y, w, h,
    fontFace: "Arial",
    fontSize: size,
    color: navy,
    margin: 0,
    valign: "top",
    breakLine: false,
    ...options
  });
}

function page(title, subtitle = "") {
  const slide = pptx.addSlide();

  slide.background = { color: "FFFFFF" };

  text(slide, title, 0.65, 0.38, 12, 0.65, 28, { bold: true });

  if (subtitle)
    text(slide, subtitle, 0.65, 1.05, 12, 0.42, 14, { color: gray });

  slide.addShape(pptx.ShapeType.line, {
    x: 0.65, y: 7.04, w: 12.03, h: 0,
    line: { color: "CBD5E1", width: 1 }
  });

  text(slide, "MSc research | North South University", .65, 7.15, 10, .22, 9, { color: gray });
  text(slide, String(pptx._slides.length), 11.95, 7.15, .7, .22, 9, { align: "right", color: gray });

  return slide;
}

function notes(slide, body, sources = []) {
  slide.addNotes(
    body + "\n\n[Sources]\n" +
    sources.join("\n") +
    "\n" + repository + "\n[/Sources]"
  );
}

function image(slide, filename, x, y, w, h) {
  const file = path.join(out, "figures", filename);
  const bytes = fs.readFileSync(file);

  const iw = bytes.readUInt32BE(16);
  const ih = bytes.readUInt32BE(20);

  const scale = Math.min(w / iw, h / ih);
  const dw = iw * scale;
  const dh = ih * scale;

  slide.addImage({
    path: file,
    x: x + (w - dw) / 2,
    y: y + (h - dh) / 2,
    w: dw,
    h: dh
  });
}

function statements(title, subtitle, items, sources = []) {
  const slide = page(title, subtitle);

  items.forEach((item, i) => {
    const y = 1.68 + i * 1.23;

    text(slide, item[0], .75, y, 11.7, .4, 20, {
      bold: true, color: teal
    });

    text(slide, item[1], .75, y + .47, 11.7, .64, 17);
  });

  notes(slide, items.map(x => x.join(": ")).join("\n"), sources);

  return slide;
}

function chart(title, subtitle, filename, comment, detail) {
  const slide = page(title, subtitle);

  text(slide, comment, .68, 1.75, 3.05, 1.8, 23, {
    bold: true, color: teal
  });

  text(slide, detail, .68, 3.75, 3.05, 2.6, 17);

  image(slide, filename, 3.95, 1.52, 8.65, 5.35);

  notes(slide, comment + "\n" + detail, [
    repository + "/tree/main/analysis",
    repository + "/tree/main/results"
  ]);

  return slide;
}

let slide = page("Simulating Network Congestion");

text(slide, "DCQCN / TIMELY / HPCC", .75, 1.9, 11.8, 1.0, 34, {
  bold: true, color: teal
});

text(slide, "Comparative evaluation using the HPCC ns-3 simulator", .75, 3.15, 11.6, 1.0, 24);

const identity = [
  "Nabid Anzum",
  "North South University | CSE 598",
  "MSc Research Project"
];

if (process.env.MSC_ID_FILE) {
  const studentId = fs.readFileSync(process.env.MSC_ID_FILE, "utf8").trim();
  if (!/^\d{10}$/.test(studentId)) throw new Error("Invalid student ID");
  identity.splice(1, 0, "Student ID: " + studentId);
}

text(slide, identity.join("\\n"), .75, 4.8, 11.7, 1.9, 18, { color: gray });

notes(slide, "Introduce the research problem and experimental software.");

statements("1. Research objectives", "Why congestion control matters", [
  ["Compare", "Evaluate three congestion-control algorithms under identical traffic inputs."],
  ["Measure", "Flow completion time, sampled queue occupancy and received PFC pause frames."],
  ["Tune", "Test ECN thresholds and sender rate recovery under controlled workloads."]
]);

statements("2. Congestion-control algorithms", "Three different congestion signals", [
  ["DCQCN", "Explicit congestion notification and feedback-based sender rate adjustment."],
  ["TIMELY", "Round-trip time and delay gradients guide transmission rates."],
  ["HPCC", "In-network telemetry provides link-load information."]
], refs);

slide = page("3. Network models", "Provisional research topologies; not calibrated physical replicas");

image(slide, "topologies.png", .8, 1.55, 11.7, 3.85);

text(slide, "100 Gbps links | 1 us link delay | 2:1 oversubscription", .8, 5.55, 11.7, .5, 20, {
  align: "center", bold: true
});

text(slide, "Larger fabric has shared leaves and single-homed hosts.", .8, 6.18, 11.7, .4, 16, {
  align: "center", color: gray
});

notes(slide, "The NSU proxy is assumed. The larger fabric does not implement independent host-facing planes.", [
  repository + "/blob/main/docs/topology-review.md"
]);

statements("4. Traffic and experimental design", "Controlled paired comparisons", [
  ["Traffic", "Scheduled ring approximation, simultaneous incast and mixed background flows."],
  ["Workloads", "Three seeds; nominal and 1.5x bulk payload sizes."],
  ["Settings", "Baseline, ECN half/double and additive increase half/double."],
  ["Coverage", "289 original executions; 108 baseline runs and 144 development tuning runs."]
]);

statements("5. Measurement methodology", "Descriptive statistics and validation", [
  ["FCT", "Short flows: payload at most 65,536 bytes. Compare nearest-rank p95."],
  ["Queues", "Sample occupancy every 100 ns in 1,000-byte histogram bins."],
  ["PFC", "Count received pause frames, not pause duration."],
  ["Statistics", "Mean across three run-level statistics; error bars show sample SD."]
]);

chart(
  "6. Short-flow completion time",
  "Larger fabric / higher bulk load",
  "short-fct.png",
  "HPCC wins 12 of 12 baseline scenarios.",
  `In the high-bulk background case, short-flow p95 is ${data.background_short_p95_reduction_pct.toFixed(1)}% lower than DCQCN.`
);

chart(
  "7. Overall tail latency",
  "Larger fabric / higher bulk load",
  "overall-fct.png",
  "Short-flow protection has a trade-off.",
  "DCQCN wins nine baseline scenarios for overall p95; TIMELY wins three."
);

chart(
  "8. Peak queue occupancy",
  "Larger fabric / higher bulk load",
  "peak-queue.png",
  "HPCC reduces sampled peak queues.",
  "Lowest mean peak queue in all 12 baseline scenarios."
);

chart(
  "9. PFC pause frames",
  "Larger fabric / higher bulk load",
  "pfc.png",
  "Incast exposes congestion pressure.",
  "DCQCN: 394 frames.\nTIMELY: 433 frames.\nHPCC: zero frames.\nTotals across three trials."
);

slide = page("10. Parameter sensitivity", "All 72 development comparisons retained");

image(slide, "sensitivity.png", .65, 1.48, 12, 5.45);

notes(slide, "Positive values indicate lower short-flow p95. These development comparisons do not establish held-out performance.", [
  repository + "/blob/main/analysis/tables/parameter-sensitivity.csv"
]);

chart(
  "11. Held-out tuning recommendation",
  "Exploratory parameter evaluation",
  "heldout.png",
  "Earlier ECN marking for DCQCN incast.",
  `Kmin/Kmax: 400/1600 to 200/800.\nNominal improvement: ${data.nominal_tuning_improvement_pct.toFixed(2)}%.\nHigher bulk: ${data.high_bulk_tuning_improvement_pct.toFixed(2)}%.`
);

slide = page("12. Working live demonstration", "Fresh ns-3 executions, not a static dashboard");

const drows = [[
  "Algorithm", "Flows", "Short p95 us", "Overall p95 us", "Peak queue", "PFC"
]];

for (const r of data.demo) {
  drows.push([
    r.algorithm.toUpperCase(),
    r.completed_flows,
    Number(r.short_fct_p95_us).toFixed(3),
    Number(r.fct_p95_us).toFixed(3),
    r.queue_max_bin_kb,
    r.pfc_pause_frames
  ]);
}

slide.addTable(drows, {
  x: .75, y: 1.8, w: 11.8, h: 2.25,
  colW: [1.8, 1.15, 2.15, 2.25, 2.4, 2.05],
  rowH: .57,
  fontFace: "Arial",
  fontSize: 15,
  color: navy,
  border: { type: "solid", color: "D8E2EA", pt: .6 },
  margin: .1,
  align: "center"
});

text(slide, "189/189 flows completed per run. Both demonstrations matched all nine raw reference files.", .85, 4.7, 11.6, .9, 23, {
  color: teal, bold: true
});

notes(slide, "Demonstrate the configurable scripts/demo.py interface.", [
  repository + "/tree/main/demo-evidence",
  repository + "/blob/main/docs/live-demo.md"
]);

statements("13. Reproducibility", "Verified software and evidence", [
  ["584 total executions", "289 original + 289 clean reproduction + 6 demonstration and rehearsal."],
  ["88,536 original flow records", "All original offered flows completed."],
  ["692,183,072 queue samples", "Independent audit of all 286 research cases."],
  ["867/867 raw files matched", "Clean same-host rebuild and reproduction passed."]
]);

statements("14. Limitations", "What the experiments do not establish", [
  ["Physical calibration", "Actual North South University cluster specifications and Project 6 measurements unavailable."],
  ["Network planes", "Shared-leaf larger fabric is not an independent dual-plane network."],
  ["Collective communication", "Scheduled ring traffic is not synchronized all-reduce."],
  ["Generalization", "Three workload seeds; exploratory post-hoc parameter recommendation."]
]);

statements("15. Conclusion", "Choose congestion control according to the objective", [
  ["HPCC", "Best short-flow p95 and sampled queue occupancy in the tested baseline scenarios."],
  ["DCQCN and TIMELY", "Better overall p95 flow completion in the tested configurations."],
  ["Recommended candidate", "Earlier ECN marking for larger-network DCQCN incast."],
  ["Next research", "Calibrate topology and test independent planes, synchronized collectives and more seeds."]
]);

statements("16. References and research repository", "Complete experimental evidence is available on GitHub", [
  ["DCQCN", "Zhu et al., ACM SIGCOMM 2015. DOI: 10.1145/2785956.2787484"],
  ["TIMELY", "Mittal et al., ACM SIGCOMM 2015. DOI: 10.1145/2785956.2787510"],
  ["HPCC", "Li et al., ACM SIGCOMM 2019. DOI: 10.1145/3341302.3342085"],
  ["Research repository", repository]
], refs);

pptx.writeFile({
  fileName: path.join(out, "research-presentation.pptx")
}).then(() => {
  console.log("PowerPoint generated:", pptx._slides.length, "slides");
}).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
