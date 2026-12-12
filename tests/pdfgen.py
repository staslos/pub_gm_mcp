"""Write tiny PDFs for tests: text pages and optional bookmarks. Original test content only."""

from __future__ import annotations

from pathlib import Path


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path: Path, pages: list[list[str]],
             bookmarks: list[tuple[str, int]] | None = None) -> Path:
    """pages: lines of text per page. bookmarks: (title, 1-based page)."""
    objs: list[bytes] = []

    def add(body: str | bytes) -> int:
        objs.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objs)

    catalog = add("")  # filled later
    pages_obj = add("")
    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    for lines in pages:
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 740 Td"]
        for line in lines:
            ops.append(f"({_esc(line)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 612 792] "
                            f"/Resources << /Font << /F1 {font} 0 R >> >> "
                            f"/Contents {content} 0 R >>"))
    outlines_ref = ""
    if bookmarks:
        outlines = add("")
        item_ids = [add("") for _ in bookmarks]
        for i, (title, page) in enumerate(bookmarks):
            parts = [f"/Title ({_esc(title)})", f"/Parent {outlines} 0 R",
                     f"/Dest [{page_ids[page - 1]} 0 R /Fit]"]
            if i > 0:
                parts.append(f"/Prev {item_ids[i - 1]} 0 R")
            if i < len(item_ids) - 1:
                parts.append(f"/Next {item_ids[i + 1]} 0 R")
            objs[item_ids[i] - 1] = f"<< {' '.join(parts)} >>".encode("latin-1")
        objs[outlines - 1] = (f"<< /Type /Outlines /First {item_ids[0]} 0 R "
                              f"/Last {item_ids[-1]} 0 R /Count {len(item_ids)} >>").encode()
        outlines_ref = f" /Outlines {outlines} 0 R"
    objs[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R{outlines_ref} >>".encode()
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    objs[pages_obj - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    path.write_bytes(bytes(out))
    return path
