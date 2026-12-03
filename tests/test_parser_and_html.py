import pytest

from clausereview.html_report import render_html
from clausereview.parser import parse_pages, parse_pdf
from clausereview.schema import Clause, Document


def test_parse_pages_merges_cross_page_tables_and_text():
    pages = [
        {"page": 2, "text": "Second page.", "tables": [[["Item", "Amount"], ["Support", "500 元"]]]},
        {"page": 1, "text": "First page.", "tables": [[["Item", "Amount"], ["Setup", "1,200 元"]]]},
    ]
    doc, tables = parse_pages("demo-contract", pages)
    assert doc.doc_id == "demo-contract"
    assert doc.text == "First page.\n\nSecond page."
    assert tables == [[
        ("Setup", "Amount", "1200", "元"),
        ("Support", "Amount", "500", "元"),
    ]]


def test_parse_pdf_gives_clear_message_without_docling(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("docling"):
            raise ImportError("no docling")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="docling"):
        parse_pdf("dummy.pdf")


def test_render_html_highlights_and_marks_review():
    doc = Document(doc_id="c1", text="This Agreement is governed by New York law.")
    clauses = [
        Clause(category="Governing Law", text="governed by New York law", start=18, end=42, confidence=0.95, grounded=True),
        Clause(category="Audit Rights", text="hallucinated text <script>", start=0, end=0, confidence=0.3, grounded=False),
    ]
    out = render_html(doc, clauses, table_tuples=[("Setup", "Amount", "1200", "元")])
    assert "c1" in out
    assert '<mark class="hl ok"' in out
    assert "需复核" in out and "已核验" in out
    assert "&lt;script&gt;" in out
    assert "1200" in out and "元" in out


def test_render_html_localizes_category_by_contract_language():
    zh_doc = Document(doc_id="zh", text="本协议由甲乙双方签署，适用中华人民共和国法律。")
    en_doc = Document(doc_id="en", text="This Agreement shall be governed by New York law.")
    c = Clause(category="Governing Law", text="适用中华人民共和国法律", start=11, end=23, confidence=0.95, grounded=True)
    zh_html = render_html(zh_doc, [c])
    en_html = render_html(en_doc, [c.model_copy(update={"text": "governed by New York law", "start": 24, "end": 48})])
    assert "适用法律" in zh_html
    assert "Governing Law" in en_html and "适用法律" not in en_html
