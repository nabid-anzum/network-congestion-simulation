# Academic submission

North South University, Bangladesh
MSc research project: Simulating Network Congestion

## Documents

- [Formatted research report](research-report.pdf)
- [Editable PowerPoint presentation](research-presentation.pptx)
- [Report preview](previews/report-contact-sheet.png)
- [Report-ready figures](figures/)
- [Document validation results](document-validation.json)
- [Document-generation evidence](validation-logs/)

The presentation contains one cover slide and sixteen
content slides.

## Regeneration

The report and slide generators are included:

- build_report.py
- build_slides.js
- validate_documents.py

Exact Python dependencies are recorded in requirements.txt.
Node dependencies are recorded in package-lock.json.

All charts are derived from the verified experimental data
in the original research repository.

## Verification

From this directory:

    sha256sum -c SHA256SUMS

## Academic review status

The documents are academic review copies.

Student identification, university ID, supervisor details,
institutional formatting and human visual approval remain
outstanding.

The NSU network is a provisional proxy. Actual university
cluster specifications and Project 6 measurements were not
supplied.

The larger fabric uses shared leaf switches rather than
verified independent host-facing network planes.

The all-reduce workload is an open-loop ring approximation.

See ../START-HERE.md for the working simulator, original
experimental data, reproducibility tests and demonstration.

The earlier validation failure was caused by an incorrect
expected slide count. The corrected validator checks all
seventeen intended slides and their titles.
