from fastapi.testclient import TestClient

from clausereview.web import SAMPLE_CONTRACT, app

client = TestClient(app)


def test_web_index_and_keyword_review():
    r = client.get("/")
    assert r.status_code == 200
    assert "合同条款审查系统" in r.text

    res = client.post("/review", data={"doc_id": "demo", "text": SAMPLE_CONTRACT, "extractor": "keyword"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] >= 4
    assert body["grounded"] == body["total"]
    assert '<mark class="hl ' in body["html"]
    assert "需复核" in body["html"]


def test_web_rejects_empty_and_missing_key():
    assert client.post("/review", data={"text": "", "extractor": "keyword"}).status_code == 400
    assert client.post("/review", data={"text": "hello", "extractor": "llm", "api_key": ""}).status_code == 400


def test_web_chinese_sample_review():
    from clausereview.web import SAMPLE_CONTRACT_ZH

    res = client.post("/review", data={"doc_id": "zh-demo", "text": SAMPLE_CONTRACT_ZH, "extractor": "keyword"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] >= 4
    assert body["grounded"] == body["total"]
