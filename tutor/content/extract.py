"""PDF text extraction and cleanup (build time only; needs pypdf)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

# Sound-effect tags in OCW transcripts/captions, e.g. [SQUEAKING]. [INAUDIBLE] is kept
# because it marks a gap inside a sentence.
_SOUND_TAG = re.compile(r"\[(?!INAUDIBLE\])[A-Z][A-Z ,'-]*\]")
_PAGE_NUMBER_LINE = re.compile(r"^\s*\d{1,3}\s*$")
_RUNNING_HEADER = re.compile(r"^\s*\d{1,3}\s+Lecture\s+\d+:.*$")
# OCW third-party image notices, e.g. "Figures above © sources unknown. All rights reserved.
# This content is excluded from our Creative Commons license. See https://ocw.mit.edu/fairuse
# for more information." They are licensing boilerplate, not lecture content.
_OCW_IMAGE_NOTICE = re.compile(
    r"\b(?:Brain image|Images?|Photos?|Figures?)\b[^©]{0,40}©.*?Creative Commons license\."
    # the URL may be broken by a PDF line break ("https://ocw. mit.edu/fairuse")
    r"(?:\s*(?:See|For more information,?)\s*https?://ocw\.\s?mit\.edu/\s?\S+?"
    r"(?:\s+for more information)?\.)?",
    re.IGNORECASE | re.DOTALL,
)
# Whatever is left of the standard licensing sentence (wording and line breaks vary);
# short image credits such as "© Oxford Academic Journals." are kept as attribution.
_OCW_LICENSE_SENTENCE = re.compile(
    r"(?:All rights reserved\.\s*)?(?:This content is excluded from our\s+)?(?:Creative\s+)?"
    r"Commons license\.\s*(?:(?:See|For more information,?)\s*)?"
    r"(?:https?://\s?ocw\.\s?mit\.edu/\s?\S+?(?:\s+for more information)?\.)?",
    re.IGNORECASE,
)
# Fragments the PDF layout split away from that sentence.
_OCW_LICENSE_FRAGMENT = re.compile(
    r"(?:All rights reserved\.\s*)?This content is excluded from our(?:\s+Creative)?"
    r"|(?:(?:See|For more information,?)\s*)?https?://\s?ocw\.\s?mit\.edu/\s?fairuse\S*?"
    r"(?:\s+for more information)?(?:\.|(?=\s|$))",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """Unicode-normalize (fixes ligatures like 'ﬁ' -> 'fi') and drop sound tags."""
    text = unicodedata.normalize("NFKC", text)
    return _SOUND_TAG.sub(" ", text)


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def read_pdf_pages(path: Path) -> list[str]:
    """Raw text of each page, normalized but with line breaks kept."""
    from pypdf import PdfReader  # imported here so search never needs pypdf

    reader = PdfReader(str(path))
    return [normalize(page.extract_text() or "") for page in reader.pages]


def transcript_text(path: Path) -> str:
    """Whole OCW transcript as one string, minus the 'MITOCW | ...' header line."""
    pages = read_pdf_pages(path)
    lines = "\n".join(pages).splitlines()
    lines = [ln for ln in lines if not ln.strip().startswith("MITOCW |")]
    return collapse(" ".join(lines))


def document_pages(path: Path) -> list[str]:
    """Cleaned text per page (index 0 = page 1).

    Drops lines that are only a page number and running headers such as
    '2 Lecture 1: Introduction' (page number + lecture title at the top of a page).
    """
    out = []
    for raw in read_pdf_pages(path):
        kept = [
            ln
            for ln in raw.splitlines()
            if not _PAGE_NUMBER_LINE.match(ln) and not _RUNNING_HEADER.match(ln)
        ]
        text = _OCW_IMAGE_NOTICE.sub(" ", collapse("\n".join(kept)))
        text = _OCW_LICENSE_SENTENCE.sub(" ", text)
        text = collapse(_OCW_LICENSE_FRAGMENT.sub(" ", text))
        if text.startswith("MIT OpenCourseWare") and "Terms of Use" in text:
            text = ""  # OCW's standard closing page; kept as an empty page so numbering holds
        out.append(text)
    return out
