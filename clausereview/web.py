"""轻量 Web 界面：粘贴合同文本或上传文件，实时运行抽取与原文回查并预览高亮报告。

启动：
    uv run python -m clausereview.web
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from .extractors import KEYWORDS, KeywordBaseline
from .grounding import needs_review
from .html_report import render_html
from .llm import OpenAICompatExtractor, load_descriptions
from .parser import parse_pdf
from .schema import Document

app = FastAPI(title="合同条款审查系统", version="0.1.0")

# 默认使用仓库同级或环境变量指定的 CUAD 类别描述（找不到时也能照常运行）
_DESC_CANDIDATES = [
    Path(__file__).resolve().parents[2] / "cuad-src" / "category_descriptions.csv",
    Path("category_descriptions.csv"),
]

SAMPLE_CONTRACT = """Exhibit 10.16 SUPPLY CONTRACT

1. Parties & Date: This Supply Agreement (the "Agreement") is entered into as of January 15, 2026, by and between Acme Supply Co., Ltd. ("Supplier") and Shenzhen LOHAS Supply Chain Management Co., Ltd. ("Buyer").

2. Governing Law: This Agreement shall be governed by and construed in accordance with the laws of the State of New York, without regard to its conflict of law principles.

3. Termination For Convenience: Either party may terminate this Agreement at any time for convenience upon thirty (30) days' prior written notice to the other party.

4. Cap On Liability: In no event shall Supplier's aggregate liability under this Agreement exceed the total fees paid by Buyer in the twelve (12) months preceding the claim.

5. Non-Compete & Audit Rights: During the term of this Agreement, Supplier shall not compete with Buyer in the designated territory. Buyer shall have the right to audit Supplier's relevant books and records once per calendar year."""

SAMPLE_CONTRACT_ZH = """供货合作协议（示例）

1. 签约方与日期：本协议由甲乙双方于 2026 年 1 月 15 日签署。甲方为深圳乐活供应链管理有限公司，乙方为埃克米科技有限公司。

2. 适用法律：本协议的订立、效力及争议解决均受中华人民共和国法律管辖，本协议适用北京市朝阳区人民法院管辖。

3. 解除条款：协议有效期内，任何一方提前三十（30）日书面通知对方，均可随时解除本协议，无需承担违约责任。

4. 赔偿责任上限：在任何情况下，乙方在本协议项下的累计赔偿责任总额不超过甲方在索赔前十二（12）个月内实际支付的服务费用。

5. 竞业限制与审计权：合作期间，乙方不得在指定区域内与甲方开展竞争性业务，不得从事同类型竞业合作。甲方有权每年一次查阅账簿并核查相关财务记录。"""

_INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>合同条款审查系统</title>
<style>
  :root { --bg: #f6f7f9; --card: #ffffff; --border: #e5e7eb; --accent: #0f766e; --accent-hover: #0d5e58; --text: #111827; --muted: #6b7280; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); }
  header { background: var(--card); border-bottom: 1px solid var(--border); padding: 14px 24px; display: flex; align-items: center; justify-content: space-between; }
  header h1 { margin: 0; font-size: 18px; display: flex; align-items: center; gap: 8px; }
  header span.tag { font-size: 12px; background: #ccfbf1; color: #115e59; padding: 2px 8px; border-radius: 999px; font-weight: 600; }
  main { display: grid; grid-template-columns: 400px 1fr; gap: 16px; padding: 16px 24px; height: calc(100vh - 58px); }
  .panel { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; display: flex; flex-direction: column; gap: 12px; overflow: auto; }
  label { font-size: 13px; font-weight: 600; display: block; margin-bottom: 4px; }
  input[type="text"], input[type="password"], select, textarea {
    width: 100%; border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 13px; font-family: inherit;
  }
  textarea { flex: 1; min-height: 200px; resize: vertical; line-height: 1.5; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .btns { display: flex; gap: 8px; flex-wrap: wrap; }
  button { cursor: pointer; border: none; border-radius: 6px; padding: 9px 14px; font-size: 13px; font-weight: 600; }
  .primary { background: var(--accent); color: #fff; flex: 1; }
  .primary:hover { background: var(--accent-hover); }
  .primary:disabled { opacity: 0.6; cursor: wait; }
  .secondary { background: #f3f4f6; color: var(--text); border: 1px solid var(--border); }
  .hint { font-size: 12px; color: var(--muted); line-height: 1.4; }
  .preview-wrap { padding: 0; overflow: hidden; }
  .preview-bar { padding: 10px 16px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; background: #fafafa; }
  iframe { width: 100%; height: 100%; border: none; flex: 1; background: #fff; }
  .empty { padding: 48px 24px; text-align: center; color: var(--muted); font-size: 14px; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; height: auto; } iframe { min-height: 520px; } }
</style>
</head>
<body>
<header>
  <h1>合同条款审查系统 <span class="tag">Grounding + Per-Category Eval</span></h1>
  <div class="btns">
    <button type="button" class="secondary" id="loadSample">加载英文示例</button>
    <button type="button" class="secondary" id="loadSampleZh">加载中文示例</button>
    <button type="button" class="secondary" id="downloadBtn" disabled>下载 HTML 报告</button>
  </div>
</header>
<main>
  <form class="panel" id="reviewForm">
    <div>
      <label for="docId">合同名称</label>
      <input id="docId" name="doc_id" type="text" value="demo-contract">
    </div>
    <div>
      <label for="fileInput">上传合同文件（可选，支持 .txt / .md / .pdf）</label>
      <input id="fileInput" name="file" type="file" accept=".txt,.md,.pdf">
    </div>
    <div style="flex:1; display:flex; flex-direction:column;">
      <label for="contractText">或直接粘贴合同正文</label>
      <textarea id="contractText" name="text" placeholder="把英文或中文商业合同文本粘贴到这里，或者点击右上角「加载示例合同」..."></textarea>
    </div>
    <div class="row">
      <div>
        <label for="extractor">抽取模式</label>
        <select id="extractor" name="extractor">
          <option value="keyword">免费规则基线（秒出演示）</option>
          <option value="llm">DeepSeek 大模型（41 类）</option>
        </select>
      </div>
      <div>
        <label for="promptVer">提示词版本</label>
        <select id="promptVer" name="prompt_version">
          <option value="v2">v2（抑制误报，推荐）</option>
          <option value="v1">v1（基础版）</option>
        </select>
      </div>
    </div>
    <div id="llmBox" style="display:none;">
      <label for="apiKey">DeepSeek API Key（仅当次请求使用，不落盘）</label>
      <input id="apiKey" name="api_key" type="password" placeholder="sk-...（若环境变量已设置可留空）">
      <div class="hint" style="margin-top:4px;">默认使用 deepseek-flash，并自动启用磁盘哈希缓存与三级原文回查。</div>
    </div>
    <button type="submit" class="primary" id="submitBtn">开始审查并生成报告</button>
    <div class="hint" id="statusMsg"></div>
  </form>
  <section class="panel preview-wrap">
    <div class="preview-bar">
      <strong style="font-size:13px;">审查结果预览（原文高亮 + 人工复核标记）</strong>
      <span class="hint" id="summaryBadge">尚未运行</span>
    </div>
    <div class="empty" id="emptyState">点击左上角「加载示例合同」或粘贴你的合同文本，然后点「开始审查」即可看到高亮结果。</div>
    <iframe id="reportFrame" style="display:none;"></iframe>
  </section>
</main>
<script>
const sampleText = __SAMPLE_JSON__;
const sampleTextZh = __SAMPLE_ZH_JSON__;
const extractorSel = document.getElementById('extractor');
const llmBox = document.getElementById('llmBox');
const form = document.getElementById('reviewForm');
const submitBtn = document.getElementById('submitBtn');
const statusMsg = document.getElementById('statusMsg');
const summaryBadge = document.getElementById('summaryBadge');
const emptyState = document.getElementById('emptyState');
const reportFrame = document.getElementById('reportFrame');
const downloadBtn = document.getElementById('downloadBtn');
let lastHtml = '';

extractorSel.addEventListener('change', () => {
  llmBox.style.display = extractorSel.value === 'llm' ? 'block' : 'none';
});
document.getElementById('loadSample').addEventListener('click', () => {
  document.getElementById('docId').value = 'sample-supply-contract';
  document.getElementById('contractText').value = sampleText;
  statusMsg.textContent = '已填入英文示例合同，直接点「开始审查」即可体验。';
});
document.getElementById('loadSampleZh').addEventListener('click', () => {
  document.getElementById('docId').value = '中文供货协议示例';
  document.getElementById('contractText').value = sampleTextZh;
  statusMsg.textContent = '已填入中文示例合同，直接点「开始审查」即可体验。';
});
downloadBtn.addEventListener('click', () => {
  if (!lastHtml) return;
  const blob = new Blob([lastHtml], {type: 'text/html;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = (document.getElementById('docId').value || 'report') + '.html';
  a.click();
});
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  submitBtn.disabled = true;
  statusMsg.textContent = '正在抽取并回查原文...';
  try {
    const fd = new FormData(form);
    const res = await fetch('/review', {method: 'POST', body: fd});
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '审查失败');
    lastHtml = data.html;
    emptyState.style.display = 'none';
    reportFrame.style.display = 'block';
    reportFrame.srcdoc = lastHtml;
    downloadBtn.disabled = false;
    summaryBadge.textContent = `共 ${data.total} 条 | 原文落地 ${data.grounded} 条 | 需复核 ${data.needs_review} 条`;
    statusMsg.textContent = '审查完成！';
  } catch (err) {
    statusMsg.textContent = '出错：' + err.message;
  } finally {
    submitBtn.disabled = false;
  }
});
</script>
</body>
</html>"""


def _load_default_descriptions() -> dict[str, str]:
    for p in _DESC_CANDIDATES:
        if p.is_file():
            return load_descriptions(p)
    return {k: "" for k in KEYWORDS}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    import json
    return (
        _INDEX_HTML
        .replace("__SAMPLE_JSON__", json.dumps(SAMPLE_CONTRACT, ensure_ascii=False))
        .replace("__SAMPLE_ZH_JSON__", json.dumps(SAMPLE_CONTRACT_ZH, ensure_ascii=False))
    )


@app.post("/review")
async def review(
    doc_id: str = Form("contract"),
    text: str = Form(""),
    extractor: str = Form("keyword"),
    prompt_version: str = Form("v2"),
    api_key: str = Form(""),
    file: UploadFile | None = File(None),
):
    table_tuples: list[tuple[str, str, str, str]] = []
    doc_text = text.strip()
    effective_id = doc_id.strip() or "contract"

    if file is not None and file.filename:
        raw = await file.read()
        if file.filename.lower().endswith(".pdf"):
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(raw)
                tmp_path = Path(tmp.name)
            try:
                doc, tables_by_group = parse_pdf(tmp_path, doc_id=Path(file.filename).stem)
                doc_text = doc.text
                effective_id = doc.doc_id
                table_tuples = [t for grp in tables_by_group for t in grp]
            except RuntimeError as e:
                raise HTTPException(status_code=400, detail=str(e))
            finally:
                tmp_path.unlink(missing_ok=True)
        else:
            doc_text = raw.decode("utf-8", errors="replace").strip()
            effective_id = Path(file.filename).stem

    if not doc_text:
        raise HTTPException(status_code=400, detail="请粘贴合同正文，或上传非空文件。")

    doc = Document(doc_id=effective_id, text=doc_text)
    if extractor == "keyword":
        clauses = KeywordBaseline().extract(doc, list(KEYWORDS))
    elif extractor == "llm":
        desc = _load_default_descriptions()
        cats = list(desc) or list(KEYWORDS)
        effective_key = api_key.strip() or os.environ.get("CLAUSEREVIEW_API_KEY", "")
        if not effective_key:
            raise HTTPException(status_code=400, detail="使用 DeepSeek 模式请填写 API Key，或先切换为「免费规则基线」体验。")
        ex = OpenAICompatExtractor(
            descriptions=desc,
            prompt_version=prompt_version if prompt_version in ("v1", "v2") else "v2",
            api_key=effective_key,
        )
        clauses = ex.extract(doc, cats)
    else:
        raise HTTPException(status_code=400, detail=f"未知抽取模式: {extractor}")

    report_html = render_html(doc, clauses, table_tuples=table_tuples)
    return JSONResponse({
        "doc_id": effective_id,
        "total": len(clauses),
        "grounded": sum(1 for c in clauses if c.grounded),
        "needs_review": sum(1 for c in clauses if needs_review(c)),
        "html": report_html,
    })


def main() -> None:
    import uvicorn
    uvicorn.run("clausereview.web:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
