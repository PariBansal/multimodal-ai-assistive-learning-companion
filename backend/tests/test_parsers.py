from app.services.parsers import extract_text


def test_txt_parser_normalizes_line_endings():
    text, metadata = extract_text("lesson.txt", "text/plain", b"first\r\n\r\nsecond\x00")
    assert text == "first\n\nsecond"
    assert metadata["parser"] == "utf-8"


def test_docx_parser_extracts_paragraph_text():
    from io import BytesIO
    from docx import Document

    document = Document()
    document.add_paragraph("A durable learning record")
    output = BytesIO()
    document.save(output)
    text, metadata = extract_text("lesson.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", output.getvalue())
    assert text == "A durable learning record"
    assert metadata["parser"] == "python-docx"


def test_docx_parser_extracts_table_cells():
    from io import BytesIO
    from docx import Document

    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Photosynthesis"
    table.cell(0, 1).text = "Uses light energy"
    output = BytesIO()
    document.save(output)
    text, _ = extract_text("lesson.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", output.getvalue())
    assert "Photosynthesis" in text
    assert "Uses light energy" in text


def test_unknown_document_type_is_rejected():
    try:
        extract_text("script.exe", "application/octet-stream", b"no")
    except ValueError as error:
        assert "Supported formats" in str(error)
    else:
        raise AssertionError("Unsupported input should be rejected")
