"""Personal PDFs persist locally and cannot cross library roots."""

from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import pytest

from llm.rag_formatting import format_retrieved_context
from services.personal_library import (
    add_pdf, has_personal_documents, library_root, list_documents,
    remove_document, search_documents,
)


@pytest.fixture(autouse=True)
def fast_pdf_parser(monkeypatch):
    """Keep storage tests fast; exercise the Docling worker separately."""
    from services import personal_library

    def parse(pdf_bytes, page_count):
        pages = [page.extract_text() or "" for page in PdfReader(BytesIO(pdf_bytes)).pages]
        assert len(pages) == page_count
        return pages

    monkeypatch.setattr(personal_library, "_parse_pdf_pages", parse)


def text_pdf(*texts):
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    resources = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    })
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_local_root_uses_windows_account_appdata(tmp_path, monkeypatch):
    monkeypatch.delenv("AGPV_PERSONAL_LIBRARY_ROOT", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert library_root() == tmp_path / "AgPV-Assistant" / "personal_library"


def test_upload_reopen_search_delete_and_separate_roots(tmp_path):
    first_root, second_root = tmp_path / "user-a", tmp_path / "user-b"
    pdf = text_pdf("Panel spacing influences light and crop yield")
    result = add_pdf("research.pdf", pdf, root=first_root)
    assert not result["already_present"]
    assert result["page_count"] == 1
    assert (first_root / "documents" / f"{result['document_id']}.pdf").read_bytes() == pdf
    assert has_personal_documents(first_root)
    assert add_pdf("same.pdf", pdf, root=first_root)["already_present"]
    assert len(list_documents(first_root)) == 1
    assert list_documents(second_root) == []
    assert search_documents("panel spacing", root=second_root) == []
    hits = search_documents("panel spacing", root=first_root)
    assert hits and hits[0]["metadata"]["library"] == "My library"
    assert "My library: research" in format_retrieved_context(hits)
    assert remove_document(result["document_id"], root=first_root)
    assert list_documents(first_root) == []
    assert not has_personal_documents(first_root)


def test_scanned_and_invalid_pdfs_do_not_enter_library(tmp_path):
    with pytest.raises(ValueError, match="PDF"):
        add_pdf("notes.txt", b"not a pdf", root=tmp_path)
    with pytest.raises(ValueError, match="searchable text"):
        buffer = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(buffer)
        add_pdf("blank.pdf", buffer.getvalue(), root=tmp_path)
    assert list_documents(tmp_path) == []


def test_model_names_retrieve_complete_datasheet_pages(tmp_path):
    pdf = text_pdf(
        "CST280M6-20 rated power 280 W efficiency 17.21 percent dimensions 1640x992x35mm "
        + "marketing words " * 130,
        "CST320M6-60H rated power 320 W efficiency 19.0 percent dimensions 1684x1002x35mm "
        + "marketing words " * 130,
    )
    add_pdf("panels.pdf", pdf, root=tmp_path)
    hits = search_documents(
        "Compare CST280M6-20 with CST320M6-60H for maize agrivoltaics",
        n_results=2, root=tmp_path,
    )
    assert [hit["metadata"]["page"] for hit in hits] == [1, 2]
    assert "280 W efficiency 17.21" in hits[0]["text"]
    assert "320 W efficiency 19.0" in hits[1]["text"]
    assert "marketing words" in hits[0]["text"]


def test_datasheet_table_survives_indexing_and_retrieval(tmp_path, monkeypatch):
    from services import personal_library

    table = (
        "# CST280M6-20\n\n"
        "| Parameter | Value |\n| --- | --- |\n"
        "| Maximum power | 280 W |\n| Efficiency | 17.21% |\n"
        "| Dimensions | 1640 x 992 x 35 mm |"
    )
    monkeypatch.setattr(personal_library, "_parse_pdf_pages", lambda *_: [table])
    add_pdf("panel.pdf", text_pdf("dummy"), root=tmp_path)
    hits = search_documents("CST280M6-20 efficiency and dimensions", root=tmp_path)
    assert len(hits) == 1
    assert "| Efficiency | 17.21% |" in hits[0]["text"]
    assert "| Dimensions | 1640 x 992 x 35 mm |" in hits[0]["text"]
