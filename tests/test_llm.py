import json

import clausereview.llm as llm
from clausereview.llm import OpenAICompatExtractor, chunk, load_descriptions
from clausereview.schema import Document


def test_chunk_covers_text_with_overlap():
    text = ("para one line\n" * 3000)
    parts = chunk(text, size=5000, overlap=300)
    assert parts[0][0] == 0 and len(parts) > 3
    for (s, t) in parts:
        assert text[s:s + len(t)] == t
    assert parts[-1][0] + len(parts[-1][1]) == len(text)
    assert all(parts[i + 1][0] < parts[i][0] + len(parts[i][1]) for i in range(len(parts) - 1))


def test_load_descriptions(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("Category (incl. context),Description,Answer Format,Group\n"
                 "Category: Governing Law,Description: Which law governs,Answer Format: x,Group: -\n", encoding="utf-8")
    assert load_descriptions(p) == {"Governing Law": "Which law governs"}


def test_extract_grounds_and_drops_hallucinations(tmp_path, monkeypatch):
    doc = Document(doc_id="d", text="Intro.\nThis Agreement is governed by the laws of Ohio.\nEnd.")
    ex = OpenAICompatExtractor(cache_dir=tmp_path)
    reply = {"Governing Law": ["governed by the laws of Ohio", "invented clause not in text at all here"],
             "Unknown Cat": ["Intro."]}
    monkeypatch.setattr(ex, "_call", lambda passage, cats: reply)
    out = ex.extract(doc, ["Governing Law", "Audit Rights"])
    assert len(out) == 1 and doc.text[out[0].start:out[0].end] == "governed by the laws of Ohio"
    assert ex.stats["ungrounded"] == 1


def test_call_uses_cache_and_never_needs_key_when_cached(tmp_path, monkeypatch):
    ex = OpenAICompatExtractor(cache_dir=tmp_path)
    monkeypatch.delenv("CLAUSEREVIEW_API_KEY", raising=False)
    posted = []

    class R:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": json.dumps({"A": ["x"]})}}],
                                "usage": {"prompt_tokens": 5, "completion_tokens": 2}}

    monkeypatch.setenv("CLAUSEREVIEW_API_KEY", "k")
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: posted.append(1) or R())
    assert ex._call("p", ["A"]) == {"A": ["x"]}
    assert ex._call("p", ["A"]) == {"A": ["x"]}
    assert len(posted) == 1 and ex.stats["cache_hits"] == 1 and ex.stats["prompt_tokens"] == 5


def test_prompt_v2_and_cli_html_dir(tmp_path, monkeypatch):
    import pytest
    from clausereview.__main__ import main

    ex = OpenAICompatExtractor(cache_dir=tmp_path, prompt_version="v2")
    assert "Precision & Recall Guidelines" in ex.system_prompt
    with pytest.raises(ValueError, match="unknown prompt_version"):
        OpenAICompatExtractor(cache_dir=tmp_path, prompt_version="v99")

    ctx = "This Agreement shall be governed by the laws of the State of New York."
    ans = "governed by the laws of the State of New York"
    cuad = tmp_path / "cuad.json"
    cuad.write_text(
        json.dumps({"data": [{"title": "DemoDoc", "paragraphs": [{"context": ctx, "qas": [
            {"id": "DemoDoc__Governing Law", "answers": [{"text": ans, "answer_start": ctx.find(ans)}]}
        ]}]}]}),
        encoding="utf-8",
    )
    html_dir = tmp_path / "html"
    assert main(["--cuad", str(cuad), "--extractor", "keyword", "--html-dir", str(html_dir)]) == 0
    assert (html_dir / "DemoDoc.html").is_file()
