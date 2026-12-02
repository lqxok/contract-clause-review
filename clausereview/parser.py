"""文档解析层：把 PDF（通过 Docling）或按页结构化的输入转为 Document 与规整后的表格四元组。

本模块负责“解析层与抽取层解耦”：
  * 有 Docling 时：`parse_pdf(path)` 调用 Docling 提取正文与表格网格，再交给 `tables.py` 处理跨页拼接。
  * 无重型依赖时：`parse_pages(doc_id, pages)` 直接消费按页组织的文本与表格，便于单元测试与轻量接入。
"""
from __future__ import annotations

from pathlib import Path

from .schema import Document
from .tables import merge_cross_page, to_tuples


def parse_pages(doc_id: str, pages: list[dict]) -> tuple[Document, list[list[tuple[str, str, str, str]]]]:
    """把按页组织的解析结果转为 (Document, 跨页拼接后的四元组表格列表)。

    pages: [{"page": 1, "text": "...", "tables": [list[list[str]], ...]}, ...]
    """
    ordered = sorted(pages, key=lambda p: p["page"])
    full_text = "\n\n".join(p.get("text", "").strip() for p in ordered if p.get("text", "").strip())
    raw_tables = [
        {"page": p["page"], "grid": grid}
        for p in ordered
        for grid in p.get("tables", [])
        if grid
    ]
    merged_grids = merge_cross_page(raw_tables)
    tuples_by_table = [t for t in (to_tuples(g) for g in merged_grids) if t]
    return Document(doc_id=doc_id, text=full_text), tuples_by_table


def _docling_table_grid(table) -> list[list[str]]:
    """把 Docling 的 TableItem 转成二维字符串网格。"""
    grid = getattr(table.data, "grid", None)
    if not grid:
        return []
    return [[getattr(cell, "text", "").strip() for cell in row] for row in grid]


def parse_pdf(path: str | Path, doc_id: str | None = None) -> tuple[Document, list[list[tuple[str, str, str, str]]]]:
    """使用 Docling 解析 PDF 文件，返回 (Document, 四元组表格列表)。"""
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as e:
        raise RuntimeError(
            "PDF 解析需要安装 docling（请运行 `pip install -e .[llm]`），或改用 parse_pages() 传入已解析的文本。"
        ) from e

    pdf_path = Path(path)
    result = DocumentConverter().convert(str(pdf_path))
    dl_doc = result.document
    text = dl_doc.export_to_markdown()

    raw_tables: list[dict] = []
    for tbl in getattr(dl_doc, "tables", []):
        grid = _docling_table_grid(tbl)
        if not grid:
            continue
        prov = getattr(tbl, "prov", None) or []
        page_no = getattr(prov[0], "page_no", 1) if prov else 1
        raw_tables.append({"page": page_no, "grid": grid})

    merged_grids = merge_cross_page(raw_tables)
    tuples_by_table = [t for t in (to_tuples(g) for g in merged_grids) if t]
    return Document(doc_id=doc_id or pdf_path.stem, text=text), tuples_by_table
