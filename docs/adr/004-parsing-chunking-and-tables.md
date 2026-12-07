# ADR-006 & ADR-015: Structure-Aware Chunking, Three-Form Table Pipeline & Parse Quality Gate

- **Covers:** ADR-006 (Structure-Aware Chunking) & ADR-015 (Table Extraction & Verification)
- **Status:** Approved
- **Owner:** Engineering Lead

## Context
Enterprise HR and Operations policies rely heavily on structured section hierarchies and entitlement matrices (annual leave by grade, travel per-diems by country, procurement approval limits by currency). Naive fixed-character splitting severs table headers from cells and detaches qualifying footnotes, causing hallucinated numbers.

## Decision

### 1. ADR-006 — Structure-Aware Chunking & Context Prefixing
- Parse PDF (via `PyMuPDF` / layout table detector + OCR fallback check) and DOCX (`python-docx` native AST) into a unified hierarchical `ParsedDocument` tree (`headings`, `paragraphs`, `lists`, `procedures`, `tables`, `footnotes`, `page_number`).
- Segment along structural boundaries (`400–700` target tokens, `50–100` overlap, `100` min, `1,000` max).
- Prepend a **Context Header** (`[Document: {title} v{version} | Path: {h1 > h2 > h3}]`) to the string embedded into `pgvector` and `tsvector`, while storing clean `display_content` without the synthetic prefix for UI citations.

### 2. ADR-015 — Three-Form Table Indexing & Parse Quality Gate
- Persist every extracted table in `table_artifacts` (structured JSON headers, row/col cell coordinates, bound footnotes, source page, `is_entitlement_bearing` flag, confidence score).
- Index each table in **three retrieval forms**:
  1. `table_row` chunks: Self-contained key-value sentences (`"Table: Annual Leave Entitlements | Grade: L3 | Country: NG | Entitlement: 21 working days | Carry-Forward Max: 5 days | Footnote 1: Pro-rated in year of joining."`).
  2. `table` chunk: Whole-table Markdown (for tables `<= 800` tokens) so the LLM sees comparative rows intact.
  3. `table_group` chunks: `10–15` row slices with column headers and footnotes repeated in every slice for large tables.
- **Parse Quality Gate:** Compute `parse_quality_score` (`0.0–1.0`) from text coverage, heading hierarchy continuity, empty-cell ratio, and OCR confidence. Documents scoring `< 0.85`—or containing unverified `is_entitlement_bearing` tables—are blocked from `APPROVE` until a Reviewer signs off or saves `parse_overrides`.
