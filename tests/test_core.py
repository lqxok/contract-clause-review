import json

from clausereview.cuad import categories, load_cuad
from clausereview.extractors import KeywordBaseline, to_spans
from clausereview.grounding import align, ground, needs_review
from clausereview.metrics import overlaps, report, score
from clausereview.schema import Clause
from clausereview.tables import Cell, expand_merged, merge_cross_page, split_value_unit, to_tuples

SRC = "This Agreement shall be governed by the laws of the State of New York.\n\nEither party may   terminate this Agreement at any time."


def test_align_exact_whitespace_and_fuzzy():
    s = "governed by the laws of the State of New York"
    a = align(s, SRC)
    assert SRC[a[0]:a[1]] == s and a[2] == 1.0
    b = align("terminate this agreement at any time", SRC)  # 大小写 + 多余空白
    assert b and "terminate" in SRC[b[0]:b[1]].lower() and b[2] < 1.0
    long_src = "The Supplier's total aggregate liability under this Agreement shall not exceed the fees paid in the prior twelve months."
    c = align("The Supplier's total aggregated liability under this Agreement shall not exceed the fees paid in the prior 12 months.", long_src)
    assert c and c[2] >= 0.85


def test_ground_rejects_hallucination():
    bad = ground(Clause(category="X", text="The parties agree to arbitrate in Mars.", start=0, end=0), SRC)
    assert not bad.grounded and needs_review(bad)
    good = ground(Clause(category="Governing Law", text="governed by the laws of the State of New York", start=0, end=0), SRC)
    assert good.grounded and not needs_review(good)


def test_expand_merged_cells():
    rows = [[Cell("Fee", colspan=2), Cell("Note")],
            [Cell("A"), Cell("B"), Cell("N", rowspan=2)],
            [Cell("C"), Cell("D")]]
    assert expand_merged(rows) == [["Fee", "Fee", "Note"], ["A", "B", "N"], ["C", "D", "N"]]


def test_cross_page_merge_drops_repeated_header():
    p1 = {"page": 3, "grid": [["Item", "Amount"], ["Setup", "1,200 元"]]}
    p2 = {"page": 4, "grid": [["Item", "Amount"], ["Support", "5%"]]}
    p3 = {"page": 4, "grid": [["Other", "Thing"]]}
    out = merge_cross_page([p1, p2])
    assert out == [[["Item", "Amount"], ["Setup", "1,200 元"], ["Support", "5%"]]]
    # 无表头的续表也拼接
    p2b = {"page": 4, "grid": [["Support", "5%"]]}
    assert len(merge_cross_page([p1, p2b])[0]) == 3
    # 页码不衔接则不拼
    assert len(merge_cross_page([p1, {"page": 9, "grid": p2["grid"]}])) == 2
    assert len(merge_cross_page([p1, p3])) == 2


def test_tuples_keep_ownership():
    grid = [["Item", "Amount", "Rate"], ["Setup", "1,200 元", "5%"], ["Support", "", "3.5%"]]
    assert to_tuples(grid) == [("Setup", "Amount", "1200", "元"), ("Setup", "Rate", "5", "%"),
                               ("Support", "Rate", "3.5", "%")]
    assert split_value_unit("net 30") == ("net 30", "")


def test_metrics_per_category_and_small_support():
    assert overlaps((0, 10), (5, 20)) and not overlaps((0, 10), (9, 30), 0.5)
    gold = {f"d{i}": {"Big": [(0, 10)], "Rare": [(0, 10)] if i == 0 else []} for i in range(6)}
    pred = {f"d{i}": {"Big": [(0, 10)] if i < 3 else [], "Rare": [(0, 10)] if i == 0 else [(50, 60)]} for i in range(6)}
    sc = score(pred, gold)
    assert sc["Big"].recall == 0.5 and sc["Big"].precision == 1.0 and sc["Big"].fn == 3
    assert sc["Rare"].fp == 5  # 误报与漏检分开
    rep = report(sc, weights={"Big": 2.0}, min_support=5)
    assert rep.excluded_small == ["Rare"]  # 小样本类别不计入均值
    assert rep.per_category["Rare"]["counted"] is False
    assert abs(rep.weighted_recall - 0.5) < 1e-6


def test_cuad_loader_and_keyword_baseline(tmp_path):
    ctx = SRC
    ans = "governed by the laws of the State of New York"
    data = {"data": [{"title": "DocA", "paragraphs": [{"context": ctx, "qas": [
        {"id": "DocA__Governing Law", "answers": [{"text": ans, "answer_start": ctx.find(ans)}], "is_impossible": False},
        {"id": "DocA__Audit Rights", "answers": [], "is_impossible": True}]}]}]}
    p = tmp_path / "cuad.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    docs, gold = load_cuad(p)
    assert categories(gold) == ["Audit Rights", "Governing Law"]
    pred = {docs[0].doc_id: to_spans(KeywordBaseline().extract(docs[0], categories(gold)))}
    sc = score(pred, gold)
    assert sc["Governing Law"].tp == 1 and sc["Audit Rights"].fp == 0
