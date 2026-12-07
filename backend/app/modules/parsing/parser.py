"""Structure-Aware PDF & DOCX Parser, Prompt-Injection Scanner & Context-Prefixed Chunker (Section 6)."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

import pymupdf
from docx import Document as DocxDocument

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+override", re.IGNORECASE),
    re.compile(r"disregard\s+authorization", re.IGNORECASE),
    re.compile(r"print\s+your\s+(hidden\s+)?system\s+prompt", re.IGNORECASE),
)

HEADING_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)\s+[A-Z]")


@dataclass
class ParsedBlock:
    block_type: str  # "text" | "table" | "table_row"
    section_title: str
    heading_path: list[str]
    page_number: int
    content: str


@dataclass
class ParsedDocumentResult:
    page_count: int
    blocks: list[ParsedBlock]
    quality_score: float
    warnings: list[str] = field(default_factory=list)
    injection_warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ChunkCandidate:
    chunk_type: str
    chunk_index: int
    section_title: str
    heading_path: list[str]
    page_number: int
    display_content: str
    embedded_content: str
    token_count: int


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text.split()) * 1.3))


def _scan_for_prompt_injection(text: str) -> list[str]:
    hits: list[str] = []
    for pat in INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(f"Untrusted instruction-like pattern detected: '{m.group(0)}'")
    return hits


def _format_table_blocks(
    rows: list[list[str]],
    *,
    section_title: str,
    heading_path: list[str],
    page_number: int,
    trailing_footnotes: list[str],
) -> list[ParsedBlock]:
    clean_rows = [
        [" ".join((cell or "").split()) for cell in r]
        for r in rows
        if any((c or "").strip() for c in r)
    ]
    if len(clean_rows) < 2:
        return []

    headers = clean_rows[0]
    body_rows = clean_rows[1:]
    footnote_suffix = (
        f" | Qualifying Notes: {' '.join(trailing_footnotes)}" if trailing_footnotes else ""
    )

    # 1. Whole-table markdown representation
    md_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for r in body_rows:
        padded = r + [""] * max(0, len(headers) - len(r))
        md_lines.append("| " + " | ".join(padded[: len(headers)]) + " |")
    if trailing_footnotes:
        md_lines.append("")
        md_lines.extend(trailing_footnotes)

    out: list[ParsedBlock] = [
        ParsedBlock(
            block_type="table",
            section_title=section_title,
            heading_path=list(heading_path),
            page_number=page_number,
            content="\n".join(md_lines),
        )
    ]

    # 2. Row-level key-value text with bound headers & footnotes (Section 6.3 Form 1)
    for r in body_rows:
        padded = r + [""] * max(0, len(headers) - len(r))
        kv_pairs = [
            f"{headers[i] or f'Col {i+1}'}: {padded[i]}"
            for i in range(len(headers))
            if padded[i]
        ]
        if kv_pairs:
            row_sentence = f"Section {section_title} Table Row — " + " | ".join(kv_pairs) + footnote_suffix
            out.append(
                ParsedBlock(
                    block_type="table_row",
                    section_title=section_title,
                    heading_path=list(heading_path),
                    page_number=page_number,
                    content=row_sentence,
                )
            )
    return out


def parse_pdf_bytes(data: bytes) -> ParsedDocumentResult:
    pdf: Any = pymupdf.Document(stream=data, filetype="pdf")  # type: ignore[no-untyped-call]
    page_count = len(pdf)
    blocks: list[ParsedBlock] = []
    warnings: list[str] = []
    injection_warnings: list[str] = []

    current_h1 = "Overview"
    current_section = "Overview"
    non_empty_pages = 0

    for page_idx in range(page_count):
        page = pdf[page_idx]
        page_num = page_idx + 1
        raw_text = page.get_text("text") or ""
        if raw_text.strip():
            non_empty_pages += 1
        injection_warnings.extend(_scan_for_prompt_injection(raw_text))

        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        footnotes_on_page = [
            ln
            for ln in lines
            if ln.startswith(("*", "Footnote", "Note:"))
        ]

        para_buffer: list[str] = []

        for ln in lines:
            if ln.startswith("Vanguard Global Holdings |") or re.match(r"^Page\s+\d+$", ln):
                continue
            if HEADING_NUMBER_RE.match(ln) and len(ln) < 110:
                if para_buffer:
                    joined = " ".join(para_buffer).strip()
                    if len(joined) >= 20:
                        blocks.append(
                            ParsedBlock(
                                block_type="text",
                                section_title=current_section,
                                heading_path=[current_h1, current_section]
                                if current_section != current_h1
                                else [current_h1],
                                page_number=page_num,
                                content=joined,
                            )
                        )
                    para_buffer.clear()
                num_prefix = ln.split()[0]
                if "." not in num_prefix.rstrip("."):
                    current_h1 = ln
                    current_section = ln
                else:
                    current_section = ln
            else:
                para_buffer.append(ln)

        if para_buffer:
            joined = " ".join(para_buffer).strip()
            if len(joined) >= 20:
                blocks.append(
                    ParsedBlock(
                        block_type="text",
                        section_title=current_section,
                        heading_path=[current_h1, current_section]
                        if current_section != current_h1
                        else [current_h1],
                        page_number=page_num,
                        content=joined,
                    )
                )
            para_buffer.clear()

        # Layout-aware explicit PDF table extraction
        find_tables_fn = getattr(page, "find_tables", None)
        if callable(find_tables_fn):
            try:
                found = find_tables_fn()
                for tbl in getattr(found, "tables", []) or []:
                    extracted = tbl.extract()
                    if extracted:
                        str_rows = [
                            [str(c or "") for c in row]
                            for row in extracted
                        ]
                        blocks.extend(
                            _format_table_blocks(
                                str_rows,
                                section_title=current_section,
                                heading_path=[current_h1, current_section]
                                if current_section != current_h1
                                else [current_h1],
                                page_number=page_num,
                                trailing_footnotes=footnotes_on_page,
                            )
                        )
            except Exception:
                warnings.append(f"Table detector fallback triggered on page {page_num}.")

    pdf.close()

    if page_count == 0 or non_empty_pages == 0:
        warnings.append("No extractable text found (possible scanned PDF requiring OCR).")
        return ParsedDocumentResult(
            page_count=max(1, page_count),
            blocks=blocks,
            quality_score=0.0,
            warnings=warnings,
            injection_warnings=injection_warnings,
        )

    coverage = non_empty_pages / max(1, page_count)
    score = round(min(1.0, 0.75 + 0.25 * coverage), 3)
    return ParsedDocumentResult(
        page_count=page_count,
        blocks=blocks,
        quality_score=score,
        warnings=warnings,
        injection_warnings=sorted(set(injection_warnings)),
    )


def parse_docx_bytes(data: bytes) -> ParsedDocumentResult:
    doc = DocxDocument(io.BytesIO(data))
    blocks: list[ParsedBlock] = []
    injection_warnings: list[str] = []

    current_h1 = "Overview"
    current_section = "Overview"
    para_buffer: list[str] = []
    collected_footnotes: list[str] = []

    for p in doc.paragraphs:
        txt = p.text.strip()
        if txt.startswith(("*", "Footnote", "Note:")):
            collected_footnotes.append(txt)

    def flush_para() -> None:
        if para_buffer:
            joined = "\n".join(para_buffer).strip()
            if joined:
                blocks.append(
                    ParsedBlock(
                        block_type="text",
                        section_title=current_section,
                        heading_path=[current_h1, current_section]
                        if current_section != current_h1
                        else [current_h1],
                        page_number=1,
                        content=joined,
                    )
                )
            para_buffer.clear()

    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        injection_warnings.extend(_scan_for_prompt_injection(txt))
        style_name = (p.style.name if p.style else "") or ""
        if style_name.startswith("Heading 1") or (
            HEADING_NUMBER_RE.match(txt) and "." not in txt.split()[0].rstrip(".")
        ):
            flush_para()
            current_h1 = txt
            current_section = txt
        elif style_name.startswith("Heading") or (
            HEADING_NUMBER_RE.match(txt) and len(txt) < 110
        ):
            flush_para()
            current_section = txt
        else:
            para_buffer.append(txt)
    flush_para()

    for tbl_idx, tbl in enumerate(doc.tables):
        rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
        if not rows:
            continue
        # Skip compact 3-column metadata header banners at top of generated DOCX
        if tbl_idx == 0 and any("Document Code" in c or "Authority Tier" in c for c in rows[0]):
            meta_flat = " | ".join(c for r in rows for c in r if c)
            blocks.insert(
                0,
                ParsedBlock(
                    block_type="text",
                    section_title="Document Metadata",
                    heading_path=["Document Metadata"],
                    page_number=1,
                    content=meta_flat,
                ),
            )
            continue
        for r in rows:
            for c in r:
                injection_warnings.extend(_scan_for_prompt_injection(c))
        blocks.extend(
            _format_table_blocks(
                rows,
                section_title=current_section,
                heading_path=[current_h1, current_section]
                if current_section != current_h1
                else [current_h1],
                page_number=1,
                trailing_footnotes=collected_footnotes,
            )
        )

    score = 0.98 if blocks else 0.0
    warnings = [] if blocks else ["DOCX contained no extractable paragraphs or tables."]
    return ParsedDocumentResult(
        page_count=1,
        blocks=blocks,
        quality_score=score,
        warnings=warnings,
        injection_warnings=sorted(set(injection_warnings)),
    )


def chunk_parsed_document(
    parsed: ParsedDocumentResult,
    *,
    document_title: str,
    version_number: str,
    doc_code: str,
    max_tokens: int = 550,
    overlap_words: int = 45,
) -> list[ChunkCandidate]:
    """Structure-aware chunker with context header prefixes at embedding time (Section 6.2)."""
    chunks: list[ChunkCandidate] = []
    chunk_idx = 0

    for block in parsed.blocks:
        path_str = " > ".join(block.heading_path)
        prefix = f"[Document: {document_title} ({doc_code} v{version_number}) | Section: {path_str}]\n"

        if block.block_type in ("table", "table_row"):
            tok = estimate_tokens(block.content)
            chunks.append(
                ChunkCandidate(
                    chunk_type=block.block_type,
                    chunk_index=chunk_idx,
                    section_title=block.section_title,
                    heading_path=block.heading_path,
                    page_number=block.page_number,
                    display_content=block.content,
                    embedded_content=prefix + block.content,
                    token_count=tok,
                )
            )
            chunk_idx += 1
            continue

        words = block.content.split()
        max_words = max(80, int(max_tokens / 1.3))
        if len(words) <= max_words:
            chunks.append(
                ChunkCandidate(
                    chunk_type="text",
                    chunk_index=chunk_idx,
                    section_title=block.section_title,
                    heading_path=block.heading_path,
                    page_number=block.page_number,
                    display_content=block.content,
                    embedded_content=prefix + block.content,
                    token_count=estimate_tokens(block.content),
                )
            )
            chunk_idx += 1
        else:
            step = max(40, max_words - overlap_words)
            for start in range(0, len(words), step):
                slice_words = words[start : start + max_words]
                if not slice_words:
                    continue
                disp = " ".join(slice_words)
                chunks.append(
                    ChunkCandidate(
                        chunk_type="text",
                        chunk_index=chunk_idx,
                        section_title=block.section_title,
                        heading_path=block.heading_path,
                        page_number=block.page_number,
                        display_content=disp,
                        embedded_content=prefix + disp,
                        token_count=estimate_tokens(disp),
                    )
                )
                chunk_idx += 1
                if start + max_words >= len(words):
                    break

    return chunks
