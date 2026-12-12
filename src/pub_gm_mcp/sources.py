"""Sources: the user's own files, copied into the library, page-indexed and searchable.

The server reads them so Claude never has to fit a whole book into a conversation:
text per page where the format has text, page images where it doesn't.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .library import Library, check_id, read_json, write_json_atomic
from .reply import Refusal

Origin = Literal["personal_use", "original", "open_licence"]
ORIGINS = ("personal_use", "original", "open_licence")

PDF_EXT = {".pdf"}
TEXT_EXT = {".txt", ".md", ".markdown"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_FILE_BYTES = 1024 * 1024 * 1024  # 1 GiB
TEXT_PAGE_CHARS = 3000
LOW_TEXT_CHARS = 40  # fewer characters than this and a PDF page is probably a scan or a map
IMAGE_MAX_SIDE = 1568
REF_RE = re.compile(r"^src:(?P<id>[a-z0-9][a-z0-9_-]{0,63})#p(?P<a>\d+)(?:-(?P<b>\d+))?$")

PERSONAL_USE_NOTE = ("Stored in your personal library for your own play only. It is not part "
                     "of any repository: don't commit it or share it.")


def origin_note(origin: str) -> str:
    if origin == "personal_use":
        return PERSONAL_USE_NOTE
    if origin == "open_licence":
        return "Stored in your library under its open licence; keep its attribution."
    return "Stored in your library as your own original material."


def check_origin(origin: str, licence: str | None) -> None:
    if origin not in ORIGINS:
        raise Refusal(f"'{origin}' is not a known origin.",
                      "Use personal_use (from a book or file you own), original (your own "
                      "writing) or open_licence (with the licence named).")
    if origin == "open_licence" and not (licence or "").strip():
        raise Refusal("open_licence content needs the licence named.",
                      "Pass licence, e.g. 'CC BY 4.0' or 'OGL 1.0a'.")


def parse_pages(spec: str | int, page_count: int) -> list[int]:
    """'12', '12-14', '3,5,9-10' -> sorted 1-based page numbers, checked against the count."""
    pages: set[int] = set()
    for part in str(spec).replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise Refusal(f"'{spec}' is not a page range.", "Use e.g. '12', '12-14' or '3,5,9-10'.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a > b:
            a, b = b, a
        pages.update(range(a, b + 1))
    bad = [p for p in pages if p < 1 or p > page_count]
    if bad or not pages:
        raise Refusal(f"Pages {spec} are outside this source (1–{page_count}).")
    return sorted(pages)


def make_ref(source_id: str, first: int, last: int | None = None) -> str:
    return f"src:{source_id}#p{first}" + (f"-{last}" if last and last != first else "")


def parse_ref(ref: str) -> tuple[str, str]:
    m = REF_RE.match(ref.strip())
    if not m:
        raise Refusal(f"'{ref}' is not a source ref.", "Refs look like src:<source_id>#p12-14.")
    pages = m.group("a") + (f"-{m.group('b')}" if m.group("b") else "")
    return m.group("id"), pages


class Sources:
    def __init__(self, library: Library):
        self.library = library

    # -- paths ---------------------------------------------------------------
    def _dir(self, source_id: str) -> Path:
        return self.library.dir("sources", source_id)

    def manifest(self, source_id: str) -> dict[str, Any]:
        path = self._dir(source_id) / "manifest.json"
        if not path.exists():
            raise Refusal(f"No source '{source_id}'.", "Call list_sources to see what is there.")
        return read_json(path)

    def list(self) -> list[dict[str, Any]]:
        out = []
        for sid in self.library.list_ids("sources"):
            path = self._dir(sid) / "manifest.json"
            if path.exists():
                out.append(read_json(path))
        return out

    # -- registering ---------------------------------------------------------
    def register_file(self, path: str, title: str, origin: str, source: str | None = None,
                      licence: str | None = None) -> tuple[dict[str, Any], bool]:
        """Copy a file into the library and index it. Returns (manifest, already_registered)."""
        check_origin(origin, licence)
        file = Path(path).expanduser()
        if not file.is_file():
            raise Refusal(f"No file at '{path}'.", "Give the full path to the file on this "
                          "computer, e.g. /Users/you/Books/rules.pdf.")
        ext = file.suffix.lower()
        if ext not in PDF_EXT | TEXT_EXT | IMAGE_EXT:
            raise Refusal(f"'{ext}' files aren't supported yet.",
                          "Supported: PDF, plain text, Markdown, PNG, JPEG, WebP. For other "
                          "formats, paste the text with add_source_text.")
        size = file.stat().st_size
        if size > MAX_FILE_BYTES:
            raise Refusal("That file is larger than 1 GiB.", "Split it, or register chapters.")
        digest = _sha256(file)
        for existing in self.list():
            if existing.get("sha256") == digest:
                return existing, True
        source_id = self.library.new_id("sources", title)
        folder = self._dir(source_id)
        (folder / "pages").mkdir(parents=True)
        original = folder / f"original{ext}"
        shutil.copy2(file, original)
        try:
            if ext in PDF_EXT:
                fmt, pages, outline = "pdf", *_index_pdf(original)
            elif ext in TEXT_EXT:
                fmt, (pages, outline) = "text", _index_text(original.read_text(encoding="utf-8",
                                                                                errors="replace"))
            else:
                fmt, pages, outline = "image", [""], []
        except Refusal:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        except Exception as exc:  # unreadable file: leave nothing half-registered
            shutil.rmtree(folder, ignore_errors=True)
            raise Refusal(f"Couldn't read '{file.name}': {exc}",
                          "Check the file opens normally; if it is encrypted, export an "
                          "unlocked copy.") from exc
        manifest = self._write(source_id, folder, pages, outline, {
            "title": title.strip() or file.stem, "origin": origin, "source": source,
            "licence": licence, "format": fmt, "original_name": file.name,
            "original_file": original.name, "sha256": digest, "bytes": size})
        return manifest, False

    def add_text(self, title: str, text: str, origin: str, source: str | None = None,
                 licence: str | None = None) -> dict[str, Any]:
        check_origin(origin, licence)
        if not (text or "").strip():
            raise Refusal("There is no text to save.")
        source_id = self.library.new_id("sources", title)
        folder = self._dir(source_id)
        (folder / "pages").mkdir(parents=True)
        pages, outline = _index_text(text)
        return self._write(source_id, folder, pages, outline, {
            "title": title.strip() or "Pasted text", "origin": origin, "source": source,
            "licence": licence, "format": "text", "original_name": None, "original_file": None,
            "sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(text.encode())})

    def _write(self, source_id: str, folder: Path, pages: list[str],
               outline: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
        for n, text in enumerate(pages, start=1):
            (folder / "pages" / f"{n:04d}.txt").write_text(text, encoding="utf-8")
        low_text = [n for n, t in enumerate(pages, start=1) if len(t.strip()) < LOW_TEXT_CHARS]
        manifest = {
            "id": source_id, **meta, "page_count": len(pages), "outline": outline,
            "low_text_pages": low_text,
            "registered_at": datetime.now(timezone.utc).isoformat(),
            "import_status": {},
        }
        write_json_atomic(folder / "manifest.json", manifest)
        return manifest

    def set_import_status(self, source_id: str, key: str, value: Any) -> None:
        manifest = self.manifest(source_id)
        manifest.setdefault("import_status", {})[key] = value
        write_json_atomic(self._dir(source_id) / "manifest.json", manifest)

    # -- reading -------------------------------------------------------------
    def page_text(self, source_id: str, page: int) -> str:
        return (self._dir(source_id) / "pages" / f"{page:04d}.txt").read_text(encoding="utf-8")

    def read(self, source_id: str, pages: str, max_chars: int = 20000) -> tuple[str, list[int]]:
        manifest = self.manifest(source_id)
        numbers = parse_pages(pages, manifest["page_count"])
        chunks, used, total = [], [], 0
        for n in numbers:
            text = self.page_text(source_id, n)
            if not text.strip():
                text = "(no text on this page — it may be a map, art or a scan; use " \
                       "view_source_page)"
            block = f"--- page {n} ({make_ref(source_id, n)}) ---\n{text.strip()}"
            if used and total + len(block) > max_chars:
                break
            chunks.append(block[:max_chars])
            used.append(n)
            total += len(block)
        return "\n\n".join(chunks), used

    def passage(self, ref: str, heading: str | None = None, end_heading: str | None = None,
                max_chars: int = 6000) -> tuple[str, bool]:
        """Cut one keyed passage out of the book: from the heading to the next keyed heading
        (or end_heading), across a page break if needed. Plain text slicing, no AI.
        Returns (text, found): found is False when the heading wasn't on those pages."""
        source_id, spec = parse_ref(ref)
        manifest = self.manifest(source_id)
        pages = parse_pages(spec, manifest["page_count"])
        if pages[-1] < manifest["page_count"]:
            pages.append(pages[-1] + 1)          # a passage may run onto the next page
        parts = [self.page_text(source_id, n) for n in pages]
        text = "\n".join(parts)
        # where each page after the first begins, to judge whether text runs on across it
        boundaries, offset = [], 0
        for part in parts[:-1]:
            offset += len(part) + 1
            boundaries.append(offset)
        if not heading:
            first = "\n".join(self.page_text(source_id, n) for n in pages[:-1] or pages)
            return first[:max_chars], True
        start = _find_heading(text, heading)
        if start is None:
            return text[:max_chars], False
        body_from = start[1]
        end = None
        if end_heading:
            found = _find_heading(text[body_from:], end_heading)
            end = body_from + found[0] if found else None
        if end is None:
            own = re.match(r"\s*(\d+[a-z]?)", heading)
            shouty = _is_caps(text[start[0]:start[1]])
            for m in KEYED_HEADING.finditer(text, body_from):
                if own and m.group(1) == own.group(1):
                    continue
                line = text[m.start():text.find("\n", m.start()) if "\n" in text[m.start():]
                            else len(text)]
                # a capitalised key ("5. SHRINE") ends only at another capitalised key, not at
                # a numbered list inside the room ("1. piranha (ADV on attacks)")
                if shouty and not _is_caps(line):
                    continue
                end = m.start()
                break
            # a bare page number ends the passage, and so does a page that doesn't simply
            # continue the sentence (a new section's title rather than running text)
            for m in PAGE_NUMBER_LINE.finditer(text, body_from):
                if end is None or m.start() < end:
                    end = m.start()
                break
            for b in boundaries:
                if b > body_from and (end is None or b < end):
                    nxt = text[b:].lstrip()
                    prev = text[:b].rstrip()
                    continues = nxt[:1].islower() or prev[-1:] in (",", "-", "—", ";", ":")
                    if not continues:
                        end = b
                    break
        passage = text[start[0]:end].strip() if end else text[start[0]:].strip()
        if len(passage) > max_chars:
            passage = passage[:max_chars].rsplit(" ", 1)[0] + " …(continues; read_source for more)"
        return passage, True

    def search(self, query: str, source_id: str | None = None,
               limit: int = 10) -> list[dict[str, Any]]:
        terms = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 1]
        if not terms:
            raise Refusal("The search needs at least one word.")
        ids = [source_id] if source_id else [m["id"] for m in self.list()]
        hits = []
        for sid in ids:
            manifest = self.manifest(sid)
            for n in range(1, manifest["page_count"] + 1):
                text = self.page_text(sid, n)
                low = text.lower()
                if all(t in low for t in terms):
                    score = sum(low.count(t) for t in terms)
                    hits.append({"source_id": sid, "page": n, "score": score,
                                 "ref": make_ref(sid, n), "snippet": _snippet(text, terms)})
        hits.sort(key=lambda h: (-h["score"], h["source_id"], h["page"]))
        return hits[: max(1, min(limit, 50))]

    def render_page(self, source_id: str, page: int,
                    crop: tuple[float, float, float, float] | None = None,
                    max_side: int = IMAGE_MAX_SIDE) -> bytes:
        """A JPEG of one page (or a crop of it, as fractions x0,y0,x1,y1 from the top left)."""
        from PIL import Image

        manifest = self.manifest(source_id)
        parse_pages(page, manifest["page_count"])
        if manifest["format"] == "text" or not manifest.get("original_file"):
            raise Refusal("This source is text only; there is no page image.",
                          "Use read_source instead.")
        original = self._dir(source_id) / manifest["original_file"]
        if manifest["format"] == "pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(original))
            try:
                pdf_page = pdf[page - 1]
                width, height = pdf_page.get_size()
                scale = min(4.0, max(1.0, 2200 / max(width, height)))
                image = pdf_page.render(scale=scale).to_pil()
                pdf_page.close()
            finally:
                pdf.close()
        else:
            image = Image.open(original)
            image.load()
        image = image.convert("RGB")
        if crop:
            x0, y0, x1, y1 = crop
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise Refusal("crop must be fractions x0,y0,x1,y1 with 0 ≤ x0 < x1 ≤ 1 and "
                              "0 ≤ y0 < y1 ≤ 1.")
            w, h = image.size
            image = image.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
        image.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=85)
        return buf.getvalue()


PAGE_NUMBER_LINE = re.compile(r"(?m)^[ \t]*\d{1,3}[ \t]*$")
KEYED_HEADING = re.compile(r"(?m)^[ \t]*(\d{1,3}[a-z]?)[ \t]*[.):][ \t]+\S")


def _is_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.8


def _find_heading(text: str, heading: str) -> tuple[int, int] | None:
    """Find a heading in page text, tolerant of case, spacing, line breaks and punctuation."""
    words = re.findall(r"\w+", heading)
    if not words:
        return None
    pattern = r"\W*".join(re.escape(w) for w in words)
    m = re.search(pattern, text, re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _index_pdf(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        pages = []
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            pages.append(textpage.get_text_range().replace("\r\n", "\n").replace("\r", "\n"))
            textpage.close()
            page.close()
        outline = []
        for bookmark in pdf.get_toc():
            dest = bookmark.get_dest()
            index = dest.get_index() if dest is not None else None
            outline.append({"title": bookmark.get_title(), "level": bookmark.level,
                            "page": index + 1 if index is not None else None})
        labels = {}
        for i in range(len(pdf)):
            label = pdf.get_page_label(i)
            if label and label != str(i + 1):
                labels[i + 1] = label
        if labels:
            outline.insert(0, {"title": "printed page labels differ from PDF page numbers",
                               "level": -1, "page": None, "labels": labels})
        return pages, outline
    finally:
        pdf.close()


def _index_text(text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Split text into pages of about TEXT_PAGE_CHARS at paragraph breaks; headings → outline."""
    paragraphs = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    pages: list[str] = []
    current = ""
    outline = []
    for para in paragraphs:
        if current and len(current) + len(para) > TEXT_PAGE_CHARS:
            pages.append(current.strip())
            current = ""
        for line in para.splitlines():
            m = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
            if m:
                outline.append({"title": m.group(2).strip(), "level": len(m.group(1)) - 1,
                                "page": len(pages) + 1})
        current += para + "\n\n"
    if current.strip() or not pages:
        pages.append(current.strip())
    return pages, outline


def _snippet(text: str, terms: list[str], width: int = 160) -> str:
    low = text.lower()
    pos = min((low.find(t) for t in terms if low.find(t) >= 0), default=0)
    start = max(0, pos - width // 3)
    snippet = " ".join(text[start:start + width].split())
    return ("…" if start else "") + snippet + "…"


def compress_ranges(numbers: list[int]) -> str:
    if not numbers:
        return "none"
    out, start, prev = [], numbers[0], numbers[0]
    for n in numbers[1:] + [None]:  # type: ignore[list-item]
        if n is not None and n == prev + 1:
            prev = n
            continue
        out.append(f"{start}" if start == prev else f"{start}-{prev}")
        if n is not None:
            start = prev = n
    return ", ".join(out)


__all__ = ["Sources", "check_id", "parse_ref", "make_ref", "compress_ranges", "origin_note"]
