"""Local PDF library for the Windows account running AgPV Assistant."""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from pypdf import PdfReader


COLLECTION_NAME = "personal_documents"
INDEX_VERSION = "docling_v1"
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PAGES = 100
CHUNK_WORDS = 180
CHUNK_OVERLAP = 30
MAX_PAGE_CONTEXT_WORDS = 1200
DOCLING_CHUNK_WORDS = 250


def library_root():
    """Keep user data outside the checkout and replaceable executable folder."""
    override = os.getenv("AGPV_PERSONAL_LIBRARY_ROOT")
    if override:
        return Path(override).expanduser()
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "AgPV-Assistant" / "personal_library"
    return Path.home() / ".agpv-assistant" / "personal_library"


def has_personal_documents(root=None):
    root = Path(root) if root is not None else library_root()
    documents = root / "documents"
    return documents.is_dir() and any(documents.glob("*.pdf"))


def _collection(root, create=False):
    from rag.vector_db import get_chroma_client, get_or_create_collection

    db_path = root / "chroma"
    if not create and not db_path.exists():
        return None
    if create:
        db_path.mkdir(parents=True, exist_ok=True)
    client = get_chroma_client(db_path)
    return get_or_create_collection(client, COLLECTION_NAME)


def _parse_pdf_pages(pdf_bytes, page_count):
    """Run Docling outside the app process to avoid native library conflicts."""
    with tempfile.TemporaryDirectory(prefix="agpv-pdf-") as temporary:
        source = Path(temporary) / "upload.pdf"
        output = Path(temporary) / "pages.json"
        source.write_bytes(pdf_bytes)
        command = [
            sys.executable, "-m", "services.personal_pdf_docling_worker",
            str(source), str(output), str(page_count),
        ]
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            result = subprocess.run(
                command, cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, timeout=900, **options,
            )
        except subprocess.TimeoutExpired as error:
            raise ValueError("PDF parsing took too long. Try a shorter PDF.") from error
        if result.returncode != 0 or not output.is_file():
            raise ValueError("The PDF could not be parsed with Docling.")
        pages = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(pages, list) or len(pages) != page_count:
            raise ValueError("The PDF parser returned incomplete page text.")
        return pages


def _markdown_chunks(markdown):
    """Keep Docling table blocks intact while limiting ordinary text chunks."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", markdown) if block.strip()]
    chunks = []
    current = []
    current_words = 0
    for block in blocks:
        block_words = len(block.split())
        if current and current_words + block_words > DOCLING_CHUNK_WORDS:
            chunks.append("\n\n".join(current))
            current, current_words = [], 0
        if block_words > DOCLING_CHUNK_WORDS and not block.lstrip().startswith("|"):
            words = block.split()
            chunks.extend(
                " ".join(words[start:start + DOCLING_CHUNK_WORDS])
                for start in range(0, len(words), DOCLING_CHUNK_WORDS)
            )
        else:
            current.append(block)
            current_words += block_words
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def _pdf_chunks(pdf_bytes, title, document_id):
    if not pdf_bytes or len(pdf_bytes) > MAX_PDF_BYTES:
        raise ValueError("Upload a PDF smaller than 20 MB.")
    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=False)
        page_count = len(reader.pages)
    except Exception as error:
        raise ValueError("The uploaded file could not be read as a PDF.") from error
    if not 1 <= page_count <= MAX_PAGES:
        raise ValueError("PDFs must contain between 1 and 100 pages.")

    pages = _parse_pdf_pages(pdf_bytes, page_count)
    chunks = []
    for page_number, markdown in enumerate(pages, start=1):
        for chunk_index, text in enumerate(_markdown_chunks(str(markdown or ""))):
            chunks.append({
                "id": f"{document_id}:{page_number}:{chunk_index}",
                "text": text,
                "metadata": {
                    "document_id": document_id,
                    "title": title,
                    "source": title + ".pdf",
                    "page": page_number,
                    "library": "My library",
                    "page_count": page_count,
                    "index_version": INDEX_VERSION,
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                },
            })
    if not chunks:
        raise ValueError("No searchable text was found in this PDF.")
    return chunks, page_count


def add_pdf(file_name, pdf_bytes, root=None):
    """Index one PDF and retain its original file; identical files are deduplicated."""
    name = Path(str(file_name or "")).name
    if not name.lower().endswith(".pdf"):
        raise ValueError("Upload a PDF file.")
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes or len(pdf_bytes) > MAX_PDF_BYTES:
        raise ValueError("Upload a PDF smaller than 20 MB.")
    root = Path(root) if root is not None else library_root()
    document_id = sha256(pdf_bytes).hexdigest()
    collection = _collection(root, create=True)
    existing = collection.get(where={"document_id": document_id}, include=["metadatas"], limit=1)
    if existing["ids"] and existing["metadatas"][0].get("index_version") == INDEX_VERSION:
        return {"document_id": document_id, "already_present": True}
    chunks, page_count = _pdf_chunks(pdf_bytes, Path(name).stem, document_id)
    pdf_path = root / "documents" / f"{document_id}.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    previous_pdf = pdf_path.read_bytes() if pdf_path.exists() else None
    previous_records = (
        collection.get(where={"document_id": document_id}, include=["documents", "metadatas"])
        if existing["ids"] else None
    )
    pdf_path.write_bytes(pdf_bytes)
    try:
        if previous_records:
            collection.delete(where={"document_id": document_id})
        collection.add(
            ids=[chunk["id"] for chunk in chunks],
            documents=[chunk["text"] for chunk in chunks],
            metadatas=[chunk["metadata"] for chunk in chunks],
        )
    except Exception:
        collection.delete(where={"document_id": document_id})
        if previous_records:
            collection.add(
                ids=previous_records["ids"],
                documents=previous_records["documents"],
                metadatas=previous_records["metadatas"],
            )
        if previous_pdf is None:
            pdf_path.unlink(missing_ok=True)
        else:
            pdf_path.write_bytes(previous_pdf)
        raise
    return {"document_id": document_id, "already_present": False,
            "reindexed": bool(previous_records),
            "page_count": page_count, "chunk_count": len(chunks)}


def list_documents(root=None):
    root = Path(root) if root is not None else library_root()
    collection = _collection(root)
    if collection is None:
        return []
    records = collection.get(include=["metadatas"])
    documents = {}
    for metadata in records.get("metadatas") or []:
        document_id = metadata.get("document_id")
        if not document_id:
            continue
        if document_id not in documents:
            documents[document_id] = {
                "document_id": document_id,
                "title": metadata.get("title") or "Untitled PDF",
                "page_count": metadata.get("page_count"),
                "uploaded_at": metadata.get("uploaded_at"),
                "chunk_count": 0,
            }
        documents[document_id]["chunk_count"] += 1
    return sorted(documents.values(), key=lambda item: item["uploaded_at"] or "", reverse=True)


def remove_document(document_id, root=None):
    root = Path(root) if root is not None else library_root()
    if not isinstance(document_id, str) or len(document_id) != 64 or any(
        character not in "0123456789abcdef" for character in document_id
    ):
        raise ValueError("Invalid document ID.")
    collection = _collection(root)
    if collection is None:
        return False
    existing = collection.get(where={"document_id": document_id}, limit=1)
    if not existing["ids"]:
        return False
    collection.delete(where={"document_id": document_id})
    (root / "documents" / f"{document_id}.pdf").unlink(missing_ok=True)
    return True


def search_documents(query, n_results=3, root=None):
    """Find relevant PDF pages, preserving tables split across stored chunks."""
    root = Path(root) if root is not None else library_root()
    collection = _collection(root)
    if collection is None or collection.count() == 0:
        return []
    from rag.vector_db import format_query_results, query_collection

    if not str(query or "").strip() or n_results < 1:
        return []

    candidates = []
    seen_pages = set()
    page_distances = {}

    def add_page(metadata):
        key = (metadata.get("document_id"), metadata.get("page"))
        if not key[0] or not isinstance(key[1], int) or key in seen_pages:
            return
        seen_pages.add(key)
        candidates.append(key)

    # Exact product identifiers are more reliable than semantic similarity for
    # datasheet comparisons. Chroma's contains operator matches stored text.
    identifiers = [
        token for token in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{4,}\b", str(query))
        if any(character.isdigit() for character in token)
    ]
    for identifier in dict.fromkeys(identifiers[:5]):
        matches = collection.get(
            where_document={"$contains": identifier},
            include=["metadatas"], limit=12,
        )
        for metadata in matches.get("metadatas") or []:
            add_page(metadata or {})

    # Pull extra vector candidates so multiple chunks from one page do not
    # crowd out other relevant pages.
    vector_hits = format_query_results(
        query_collection(collection, query, n_results=max(n_results * 4, 12))
    )
    for hit in vector_hits:
        metadata = hit.get("metadata") or {}
        key = (metadata.get("document_id"), metadata.get("page"))
        page_distances[key] = min(
            page_distances.get(key, float("inf")), hit["distance"]
        )
        add_page(metadata)

    results = []
    for document_id, page in candidates[:n_results]:
        records = collection.get(
            where={"$and": [{"document_id": document_id}, {"page": page}]},
            include=["documents", "metadatas"],
        )
        ordered = sorted(
            zip(records.get("ids") or [], records.get("documents") or [],
                records.get("metadatas") or []),
            key=lambda record: int(record[0].rsplit(":", 1)[-1]),
        )
        if not ordered:
            continue
        if ordered[0][2].get("index_version") == INDEX_VERSION:
            page_text = "\n\n".join(passage for _, passage, _ in ordered)
        else:
            words = []
            for _, passage, _ in ordered:
                passage_words = passage.split()
                overlap = min(CHUNK_OVERLAP, len(words), len(passage_words))
                while overlap and words[-overlap:] != passage_words[:overlap]:
                    overlap -= 1
                words.extend(passage_words[overlap:])
            page_text = " ".join(words)
        results.append({
            "id": f"{document_id}:{page}",
            "text": " ".join(page_text.split()[:MAX_PAGE_CONTEXT_WORDS])
                    if ordered[0][2].get("index_version") != INDEX_VERSION
                    else page_text,
            "metadata": ordered[0][2],
            "distance": page_distances.get((document_id, page)),
        })
    return results
