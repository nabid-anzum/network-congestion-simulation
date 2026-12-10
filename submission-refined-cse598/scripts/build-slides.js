const fs = require("fs");
const path = require("path");

const [out, privateDir, modulePath] = process.argv.slice(2);

const PptxGenJS = require(modulePath);

const content = JSON.parse(
    fs.readFileSync(
        path.join(out, "presentation-content.json"), "utf8"
    )
);

const privateID = fs.readFileSync(
    path.join(privateDir, "student-id.txt"), "utf8"
).trim();

if (!/^\d{10}$/.test(privateID)) {
    throw new Error("Invalid private identity");
}

async function build(destination, includeID) {
    const pptx = new PptxGenJS();

    pptx.layout = "LAYOUT_WIDE";
    pptx.author = content.author;
    pptx.subject = "CSE 598 refined network congestion research";
    pptx.title = content.title;

    const W = 40 / 3;
    const H = 7.5;

    for (let i = 0; i < content.slides.length; i++) {
        const item = content.slides[i];

        const slide = pptx.addSlide();

        slide.background = { color: "FFFFFF" };

        slide.addText(item.title, {
            x: 0.6, y: 0.30, w: 12.1, h: 0.65,
            fontFace: "Arial",
            fontSize: i === 0 ? 34 : 29,
            bold: true,
            color: "19324A",
            margin: 0,
            breakLine: false
        });

        slide.addShape(pptx.ShapeType.line, {
            x: 0.6, y: 1.08, w: 12.1, h: 0,
            line: { color: "137E73", width: 2 }
        });

        if (item.figure) {
            const figure = content.figures[item.figure];

            const availableW = 12.1;
            const availableH = 5.15;

            const ratio = figure.width / figure.height;

            const iw = Math.min(
                availableW,
                availableH * ratio
            );

            const ih = iw / ratio;

            const x = (W - iw) / 2;
            const y = 1.22 + (availableH - ih) / 2;

            if (x < 0 || y < 0 || x + iw > W || y + ih > H) {
                throw new Error("Figure exceeds slide bounds");
            }

            slide.addImage({
                path: path.join(out, figure.file),
                x, y, w: iw, h: ih
            });

            slide.addText(item.takeaway, {
                x: 0.65, y: 6.43,
                w: 12.0, h: 0.52,
                fontFace: "Arial",
                fontSize: 17,
                bold: true,
                color: "137E73",
                margin: 0,
                valign: "mid"
            });

        } else {
            let y = i === 0 ? 2.05 : 1.57;

            if (item.subtitle) {
                slide.addText(item.subtitle, {
                    x: 0.65, y: 1.35,
                    w: 12.0, h: 0.45,
                    fontFace: "Arial",
                    fontSize: 22,
                    color: "137E73",
                    margin: 0
                });
            }

            const items = [...item.items];

            if (i === 0 && includeID) {
                items.splice(1, 0, "Student ID: " + privateID);
            }

            for (const text of items) {
                const size = text.length > 95 ? 19 : 23;

                slide.addText(text, {
                    x: 0.8, y,
                    w: 11.8, h: 0.85,
                    fontFace: "Arial",
                    fontSize: size,
                    color: "263747",
                    margin: 0.04,
                    valign: "mid"
                });

                y += 1.04;
            }

            if (y > 6.8) {
                throw new Error("Slide text layout overflow");
            }
        }

        slide.addText(
            "CSE 598 | North South University",
            {
                x: 0.6, y: 7.11, w: 10.5, h: 0.22,
                fontSize: 9, color: "576879",
                margin: 0
            }
        );

        slide.addText(String(i + 1), {
            x: 12.1, y: 7.11, w: 0.55, h: 0.22,
            fontSize: 9, color: "576879",
            align: "right", margin: 0
        });

        const notes = [
            item.title,
            item.takeaway || item.items.join("\n"),
            "",
            "[Sources]",
            "refined/evidence/campaign/baseline-aggregates.csv",
            "refined/evidence/campaign/recommendations.csv",
            "refined/evidence/dual-plane/summary.csv",
            "refined/verification.json",
            ...(item.sources || []),
            "[/Sources]"
        ];

        slide.addNotes(notes.join("\n"));
    }

    await pptx.writeFile({ fileName: destination });

    console.log("Generated presentation:", content.slides.length, "slides");
}

(async () => {
    await build(
        path.join(out, "research-presentation.pptx"),
        false
    );

    await build(
        path.join(privateDir, "research-presentation.pptx"),
        true
    );

    console.log("PRESENTATIONS GENERATED");
})().catch(error => {
    console.error(error);
    process.exit(1);
});
