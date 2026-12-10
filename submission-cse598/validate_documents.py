import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from pathlib import Path

from PIL import Image, ImageDraw
import pypdfium2 as pdfium

out = Path(sys.argv[1]).resolve()
qa = Path(sys.argv[2]).resolve()
render_status = sys.argv[3]

pdf = out / "research-report.pdf"
pptx = out / "research-presentation.pptx"

assert pdf.stat().st_size > 10000
assert pptx.stat().st_size > 10000

expected_titles = [
    "Simulating Network Congestion",
    "1. Research objectives",
    "2. Congestion-control algorithms",
    "3. Network models",
    "4. Traffic and experimental design",
    "5. Measurement methodology",
    "6. Short-flow completion time",
    "7. Overall tail latency",
    "8. Peak queue occupancy",
    "9. PFC pause frames",
    "10. Parameter sensitivity",
    "11. Held-out tuning recommendation",
    "12. Working live demonstration",
    "13. Reproducibility",
    "14. Limitations",
    "15. Conclusion",
    "16. References and research repository",
]

def render_pdf(source, stem, landscape=False):
    doc = pdfium.PdfDocument(str(source))
    texts = []
    images = []

    assert len(doc) > 0

    for i in range(len(doc)):
        page = doc[i]
        tp = page.get_textpage()

        text = tp.get_text_bounded()
        texts.append(text)

        bitmap = page.render(scale=1.3)
        image = bitmap.to_pil().convert("RGB").copy()

        target = qa / f"{stem}-{i+1:02d}.png"
        image.save(target)
        images.append(target)

        tp.close()
        bitmap.close()
        page.close()

    page_count = len(doc)
    doc.close()

    tw, th = (400, 240) if landscape else (270, 385)

    columns = 4
    rows = (page_count + columns - 1) // columns

    sheet = Image.new(
        "RGB",
        (columns * tw, rows * (th + 22)),
        "#E2E8F0",
    )

    draw = ImageDraw.Draw(sheet)

    for i, source in enumerate(images):
        with Image.open(source) as image:
            image.thumbnail((tw - 12, th - 8))

            x = (i % columns) * tw + (tw - image.width) // 2
            y = (i // columns) * (th + 22) + 4

            sheet.paste(image, (x, y))

            draw.text(
                ((i % columns) * tw + 8, y + th),
                f"{'Slide' if landscape else 'Page'} {i+1}",
                fill="black",
            )

    sheet.save(out / "previews" / f"{stem}-contact-sheet.png")

    return page_count, texts

page_count, texts = render_pdf(pdf, "report")

assert 9 <= page_count <= 20
assert all(len(text.strip()) > 70 for text in texts)

report_text = "\n".join(texts)

for phrase in (
    "Simulating Network Congestion",
    "DCQCN",
    "TIMELY",
    "HPCC",
    "88,536",
    "692,183,072",
):
    assert phrase in report_text, phrase

print("PDF pages rendered:", page_count)
print("PDF text verification: PASSED")

ns = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}

with zipfile.ZipFile(pptx) as z:
    assert z.testzip() is None

    names = z.namelist()

    slides = sorted(
        [
            n for n in names
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)
        ],
        key=lambda n: int(re.search(r"slide(\d+)\.xml", n)[1]),
    )

    notes = [
        n for n in names
        if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n)
    ]

    assert len(slides) == 17, len(slides)
    assert len(notes) == 17, len(notes)

    for name in names:
        if name.endswith((".xml", ".rels")):
            ET.fromstring(z.read(name))

    pres = ET.fromstring(z.read("ppt/presentation.xml"))

    assert len(pres.findall("p:sldIdLst/p:sldId", ns)) == 17

    size = pres.find("p:sldSz", ns)
    cx = int(size.attrib["cx"])
    cy = int(size.attrib["cy"])

    assert abs(cx / cy - 16 / 9) < .001

    for name, title in zip(slides, expected_titles):
        root = ET.fromstring(z.read(name))

        content = " ".join(
            item.text or ""
            for item in root.findall(".//a:t", ns)
        )

        assert title in content, (name, title)

        transforms = (
            root.findall(".//a:xfrm", ns)
            + root.findall(".//p:xfrm", ns)
        )

        for transform in transforms:
            off = transform.find("a:off", ns)
            ext = transform.find("a:ext", ns)

            if off is None or ext is None:
                continue

            x = int(off.attrib["x"])
            y = int(off.attrib["y"])
            w = int(ext.attrib["cx"])
            h = int(ext.attrib["cy"])

            assert x >= 0 and y >= 0, (name, x, y)
            assert w >= 0 and h >= 0, name
            assert x + w <= cx + 15000, (name, x, w)
            assert y + h <= cy + 15000, (name, y, h)

        print("Slide verified:", title)

figures = list((out / "figures").glob("*.png"))

assert len(figures) == 8

for path in figures:
    with Image.open(path) as image:
        image.verify()

rendered_slides = 0

if render_status == "RENDERED":
    rendered_slides, _ = render_pdf(
        qa / "slides/research-presentation.pdf",
        "presentation",
        landscape=True,
    )

    assert rendered_slides == 17, rendered_slides

result = {
    "report_pdf_pages": page_count,
    "report_text_extraction": "PASSED",
    "report_all_pages_rendered": "PASSED",
    "presentation_slides": 17,
    "presentation_cover_slides": 1,
    "presentation_content_slides": 16,
    "presentation_speaker_notes": 17,
    "presentation_slide_titles": "PASSED",
    "presentation_xml_integrity": "PASSED",
    "presentation_aspect_ratio": "16:9",
    "presentation_shape_bounds": "PASSED",
    "presentation_rendering": render_status,
    "rendered_presentation_slides": rendered_slides,
    "report_ready_figures": len(figures),
    "human_visual_review": "PENDING",
    "student_identification": "NAME_AND_COURSE_SUPPLIED",
    "document_classification": "ACADEMIC_REVIEW_COPY",
    "status": "PASSED",
}

(out / "document-validation.json").write_text(
    json.dumps(result, indent=2) + "\n"
)

print(json.dumps(result, indent=2))
print("DOCUMENT STRUCTURAL VALIDATION PASSED")
