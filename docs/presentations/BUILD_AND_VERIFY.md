# Build and verify the Banbury APS mathematical-model presentation

Authoritative source:

```text
docs/presentations/banbury_aps_mathematical_model.tex
```

The checked-in PDF is a generated artifact. Rebuild it from the source whenever the source changes; do not hand-edit the PDF.

## Build

From `docs/presentations/`:

```bash
pdflatex -interaction=nonstopmode -halt-on-error banbury_aps_mathematical_model.tex
pdflatex -interaction=nonstopmode -halt-on-error banbury_aps_mathematical_model.tex
```

The second pass resolves the Beamer navigation/table-of-contents metadata.

Expected output:

```text
banbury_aps_mathematical_model.pdf
```

## Verification

Before committing a rebuilt PDF:

1. confirm LaTeX has no fatal errors or overfull boxes;
2. render every PDF page to images;
3. inspect the complete deck for clipping, overlap, broken glyphs, unreadable tables and stale runtime claims;
4. verify that benchmark file names and commands match the codebase;
5. ensure historical timing anchors are explicitly labeled historical and are not presented as current-v5 production SLA evidence.

The runtime/compute section should remain aligned with:

```text
benchmarks/runtime_matrix.yaml
scripts/run_runtime_capacity_benchmark.py
scripts/run_runtime_capacity_matrix.py
docs/RUNTIME_CAPACITY_BENCHMARK_FA.md
```

The standard process-isolated benchmark writes:

```text
capacity_benchmark.json
CAPACITY_REPORT.md
```

## Evidence rule

Do not replace measured fields with estimates. Current-v5 runtime, CPU and memory claims require an executed benchmark at the stated commit, on the stated hardware, with the solver status/proof ledger and independent validation result recorded.
