from app.services.parsers import extract_text


def test_txt_parser_normalizes_line_endings():
    text, metadata = extract_text("lesson.txt", "text/plain", b"first\r\n\r\nsecond\x00")
    assert text == "first\n\nsecond"
    assert metadata["parser"] == "utf-8"


def test_unknown_document_type_is_rejected():
    try:
        extract_text("script.exe", "application/octet-stream", b"no")
    except ValueError as error:
        assert "Supported formats" in str(error)
    else:
        raise AssertionError("Unsupported input should be rejected")
