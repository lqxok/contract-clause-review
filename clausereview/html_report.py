"""单文件 HTML 审核报告：展示条款清单、人工复核标记、表格四元组与原文高亮溯源。"""
from __future__ import annotations

import html

from .grounding import needs_review
from .schema import Clause, Document

CATEGORY_ZH: dict[str, str] = {
    "Document Name": "合同名称",
    "Parties": "签约方",
    "Agreement Date": "签约日期",
    "Effective Date": "生效日期",
    "Expiration Date": "到期日期",
    "Renewal Term": "续约期限",
    "Notice Period To Terminate Renewal": "终止续约通知期",
    "Governing Law": "适用法律",
    "Most Favored Nation": "最惠国条款",
    "Non-Compete": "竞业限制",
    "Exclusivity": "排他性条款",
    "No-Solicit Of Customers": "禁止招揽客户",
    "Competitive Restriction Exception": "竞争限制例外",
    "No-Solicit Of Employees": "禁止挖角员工",
    "Non-Disparagement": "禁止贬低",
    "Termination For Convenience": "任意解除权",
    "Rofr/Rofo/Rofn": "优先购买/报价/谈判权",
    "Change Of Control": "控制权变更",
    "Anti-Assignment": "禁止转让",
    "Revenue/Profit Sharing": "收入/利润分成",
    "Price Restrictions": "价格限制",
    "Minimum Commitment": "最低承诺量",
    "Volume Restriction": "数量限制",
    "Ip Ownership Assignment": "知识产权归属转让",
    "Joint Ip Ownership": "共同知识产权",
    "License Grant": "许可授权",
    "Non-Transferable License": "不可转让许可",
    "Affiliate License-Licensor": "关联方许可（许可方）",
    "Affiliate License-Licensee": "关联方许可（被许可方）",
    "Unlimited/All-You-Can-Eat-License": "无限制使用许可",
    "Irrevocable Or Perpetual License": "不可撤销/永久许可",
    "Source Code Escrow": "源代码托管",
    "Post-Termination Services": "终止后服务",
    "Audit Rights": "审计权",
    "Uncapped Liability": "无限责任",
    "Cap On Liability": "赔偿责任上限",
    "Liquidated Damages": "违约金",
    "Warranty Duration": "质保期",
    "Insurance": "保险要求",
    "Covenant Not To Sue": "不起诉承诺",
    "Third Party Beneficiary": "第三方受益人",
}


def _is_chinese(text: str) -> bool:
    """正文中包含至少 10 个中文字符时视为中文合同，避免英文合同里夹带个别中文公司名误判。"""
    return sum("\u4e00" <= ch <= "\u9fff" for ch in text) >= 10


def _display_category(category: str, use_zh: bool) -> str:
    return CATEGORY_ZH.get(category, category) if use_zh else category


def _highlight_text(text: str, clauses: list[Clause], use_zh: bool = False) -> str:
    """把已回查落地的条款区间在原文中用 <mark> 高亮（重叠区间跳过后者，避免标签交错）。"""
    grounded = sorted((c for c in clauses if c.grounded and c.end > c.start), key=lambda c: (c.start, -c.end))
    parts: list[str] = []
    cursor = 0
    for c in grounded:
        if c.start < cursor:
            continue
        if c.start > cursor:
            parts.append(html.escape(text[cursor:c.start]))
        cls = "hl review" if needs_review(c) else "hl ok"
        label = _display_category(c.category, use_zh)
        title = html.escape(f"{label} (conf={c.confidence:.2f})")
        parts.append(f'<mark class="{cls}" title="{title}">{html.escape(text[c.start:c.end])}</mark>')
        cursor = c.end
    if cursor < len(text):
        parts.append(html.escape(text[cursor:]))
    return "".join(parts)


def render_html(
    doc: Document,
    clauses: list[Clause],
    table_tuples: list[tuple[str, str, str, str]] | None = None,
) -> str:
    """生成可直接用浏览器打开的单文件 HTML 审核报告。"""
    table_tuples = table_tuples or []
    use_zh = _is_chinese(doc.text)
    review_count = sum(1 for c in clauses if needs_review(c))
    grounded_count = sum(1 for c in clauses if c.grounded)

    clause_rows = []
    for c in clauses:
        flag = needs_review(c)
        badge = '<span class="badge warn">需复核</span>' if flag else '<span class="badge ok">已核验</span>'
        loc = f"{c.start}–{c.end}" if c.grounded else "未落地"
        cat_label = _display_category(c.category, use_zh)
        clause_rows.append(
            f"<tr><td>{html.escape(cat_label)}</td><td>{badge}</td>"
            f"<td>{c.confidence:.2f}</td><td>{loc}</td>"
            f"<td>{html.escape(c.text)}</td></tr>"
        )

    tuple_rows = "".join(
        f"<tr><td>{html.escape(r)}</td><td>{html.escape(col)}</td>"
        f"<td>{html.escape(v)}</td><td>{html.escape(u)}</td></tr>"
        for r, col, v, u in table_tuples
    )
    tuple_section = ""
    if tuple_rows:
        tuple_section = (
            "<h2>表格四元组（行—列—值—单位）</h2>"
            "<table><thead><tr><th>行</th><th>列</th><th>值</th><th>单位</th></tr></thead>"
            f"<tbody>{tuple_rows}</tbody></table>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>合同条款审核报告 - {html.escape(doc.doc_id)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 1080px; margin: 24px auto; padding: 0 16px; color: #1f2937; }}
  .stats {{ display: flex; gap: 12px; margin: 16px 0; flex-wrap: wrap; }}
  .card {{ background: #f3f4f6; padding: 10px 16px; border-radius: 8px; font-size: 14px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0 24px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f9fafb; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  .badge.ok {{ background: #d1fae5; color: #065f46; }}
  .badge.warn {{ background: #fee2e2; color: #991b1b; }}
  .source {{ background: #fafafa; border: 1px solid #e5e7eb; padding: 16px; border-radius: 8px; white-space: pre-wrap; line-height: 1.65; font-size: 13px; }}
  mark.hl.ok {{ background: #bbf7d0; padding: 1px 2px; border-radius: 3px; }}
  mark.hl.review {{ background: #fecaca; padding: 1px 2px; border-radius: 3px; }}
</style>
</head>
<body>
  <h1>合同条款审核报告：{html.escape(doc.doc_id)}</h1>
  <div class="stats">
    <div class="card">抽取条款：<strong>{len(clauses)}</strong></div>
    <div class="card">原文落地：<strong>{grounded_count}</strong></div>
    <div class="card">需人工复核：<strong>{review_count}</strong></div>
    <div class="card">表格四元组：<strong>{len(table_tuples)}</strong></div>
  </div>
  <h2>条款清单</h2>
  <table>
    <thead><tr><th>类别</th><th>状态</th><th>置信度</th><th>原文区间</th><th>条款文本</th></tr></thead>
    <tbody>{"".join(clause_rows)}</tbody>
  </table>
  {tuple_section}
  <h2>原文溯源高亮</h2>
  <div class="source">{_highlight_text(doc.text, clauses, use_zh=use_zh)}</div>
</body>
</html>"""
