import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from pathlib import Path

public, private, deps = map(Path, sys.argv[1:])

sys.path.insert(0, str(deps))

import pypdfium2 as pdfium

from PIL import Image, ImageDraw

student_id = (
    private / "student-id.txt"
).read_text().strip()

assert len(student_id) == 10

def validate_pdf(directory, private_copy):
    path = directory / "research-report.pdf"

    assert path.stat().st_size > 100000

    doc = pdfium.PdfDocument(str(path))

    assert len(doc) == 15

    text = []
    images = []

    preview = directory / "previews"
    preview.mkdir(exist_ok=True)

    for i in range(len(doc)):
        page = doc[i]

        text_page = page.get_textpage()

        extracted = text_page.get_text_range()

        assert len(extracted.strip()) > 100

        text.append(extracted)

        bitmap = page.render(scale=1.3)

        image = bitmap.to_pil().convert("RGB")

        target = preview / f"report-page-{i+1:02d}.png"

        image.save(target)

        images.append(image.copy())

        text_page.close()
        bitmap.close()
        page.close()

    doc.close()

    whole = "\n".join(text)

    for phrase in (
        "Nabid Anzum",
        "North South University",
        "CSE 598",
        "77,834",
        "1,146",
        "927",
        "DCQCN",
        "TIMELY",
        "HPCC"
    ):
        assert phrase in whole, phrase

    assert (student_id in whole) == private_copy

    if not private_copy:
        assert student_id.encode() not in path.read_bytes()

    thumb_w = 225
    thumb_h = 320
    cols = 3
    nrows = (len(images) + cols - 1) // cols

    sheet = Image.new(
        "RGB",
        (cols * (thumb_w + 18), nrows * (thumb_h + 30)),
        "#E7EDF1"
    )

    draw = ImageDraw.Draw(sheet)

    for i, image in enumerate(images):
        image.thumbnail((thumb_w, thumb_h))

        x = 9 + (i % cols) * (thumb_w + 18)
        y = 8 + (i // cols) * (thumb_h + 30)

        sheet.paste(image, (x, y))

        draw.text(
            (x, y + thumb_h + 4),
            f"Page {i+1}",
            fill="#19324A"
        )

    sheet.save(preview / "report-contact-sheet.png")

    return {
        "pages": 15,
        "rendered_pages": len(images),
        "identity_validation": "PASSED",
        "student_id_included": private_copy,
        "human_visual_review": "PENDING"
    }

def validate_pptx(directory, private_copy):
    path = directory / "research-presentation.pptx"

    assert path.stat().st_size > 100000

    ns = {
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main"
    }

    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None

        names = z.namelist()

        slides = sorted(
            name for name in names
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
        )

        notes = [
            name for name in names
            if re.fullmatch(
                r"ppt/notesSlides/notesSlide\d+\.xml", name
            )
        ]

        assert len(slides) == len(notes) == 17

        presentation = ET.fromstring(
            z.read("ppt/presentation.xml")
        )

        size = presentation.find("p:sldSz", ns)

        width = int(size.attrib["cx"])
        height = int(size.attrib["cy"])

        assert abs(width / height - 16 / 9) < .001

        all_text = []

        for name in slides:
            root = ET.fromstring(z.read(name))

            slide_text = [
                node.text or ""
                for node in root.findall(".//a:t", ns)
            ]

            assert slide_text, name

            all_text.extend(slide_text)

            for transform in root.findall(".//a:xfrm", ns):
                offset = transform.find("a:off", ns)
                extent = transform.find("a:ext", ns)

                if offset is None or extent is None:
                    continue

                x = int(offset.attrib["x"])
                y = int(offset.attrib["y"])
                cx = int(extent.attrib["cx"])
                cy = int(extent.attrib["cy"])

                tolerance = 1000

                assert x >= -tolerance, name
                assert y >= -tolerance, name
                assert cx >= 0 and cy >= 0, name

                assert x + cx <= width + tolerance, name
                assert y + cy <= height + tolerance, name

        text = "\n".join(all_text)

        assert "Nabid Anzum" in text
        assert "CSE 598" in text
        assert "North South University" in text
        assert (student_id in text) == private_copy

        if not private_copy:
            assert all(
                student_id.encode() not in z.read(name)
                for name in names
                if name.endswith((".xml", ".rels"))
            )

        for name in notes:
            ET.fromstring(z.read(name))

    return {
        "slides": len(slides),
        "speaker_notes": len(notes),
        "aspect_ratio": "16:9",
        "xml_validation": "PASSED",
        "slide_bounds_validation": "PASSED",
        "identity_validation": "PASSED",
        "student_id_included": private_copy,
        "actual_slide_rendering": "NOT_PERFORMED",
        "human_visual_review": "PENDING"
    }

result = {
    "public_report": validate_pdf(public, False),
    "private_report": validate_pdf(private, True),
    "public_presentation": validate_pptx(public, False),
    "private_presentation": validate_pptx(private, True),
    "png_figures": len(list(
        (public / "figures").glob("*.png")
    )),
    "svg_figures": len(list(
        (public / "figures").glob("*.svg")
    )),
    "public_student_id_exclusion": "PASSED",
    "status": "PASSED"
}

assert result["png_figures"] == result["svg_figures"] == 7

(public / "document-validation.json").write_text(
    json.dumps(result, indent=2) + "\n"
)

print(json.dumps(result, indent=2))
print("DOCUMENT STRUCTURAL VALIDATION PASSED")
