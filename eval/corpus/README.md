# Evaluation corpus

The labelled dataset in `../labelled_dataset.jsonl` is grounded in this
directory's copy of the project's own architecture document.

- `architecture.md` — verbatim copy of the repository's `ARCHITECTURE.md`
  (checked: byte-identical to the repo root file at the time of copying).
  It is the only corpus the dataset's answerable questions are drawn from.
- `architecture.pdf` — a plain-text rendering of that Markdown file, made by
  `make_pdf.py` (DejaVu Sans Mono, so the ASCII diagrams survive). This is
  the file to upload through `POST /upload-document/`, which accepts PDF
  only. The PDF differs from the Markdown only by two dropped glyphs the
  font cannot render: the building emoji in the title and its variation
  selector. Verified after generation: the PDF extracts to 6 pages and
  contains every fact the dataset asks about (checked with PyPDF).
- `make_pdf.py` — the generator script. Re-run it after any change to the
  Markdown source: `python eval/corpus/make_pdf.py` (requires `fpdf2`).

Why this document: it is a real project document with specific, checkable
facts (ports, chunk sizes, component names), so the
questions test retrieval of stated facts rather than general knowledge.
Its limits are the dataset's limits: it says nothing about model names,
index names, API keys, costs, version numbers, or measured latency, which
is exactly what the 15 unanswerable questions probe.
