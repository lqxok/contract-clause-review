"""表格处理：展开合并单元格、按表头相似度拼接跨页表格、转成 行-列-值-单位 四元组。

输入是 Docling 之类解析器给出的二维网格；合并单元格用 Cell(text, rowspan, colspan) 表示。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class Cell:
    text: str
    rowspan: int = 1
    colspan: int = 1


def expand_merged(rows: list[list[Cell | None]]) -> list[list[str]]:
    """把带 span 的单元格铺平成规则矩阵，合并区域内每格都填入同一文本。
    rows 中被合并覆盖的位置可以省略（该行较短）或为 None。"""
    grid: dict[tuple[int, int], str] = {}
    for r, row in enumerate(rows):
        c = 0
        for cell in row:
            while (r, c) in grid:  # 跳过被上方合并单元格占用的列
                c += 1
            if cell is None:
                c += 1
                continue
            for dr in range(cell.rowspan):
                for dc in range(cell.colspan):
                    grid[(r + dr, c + dc)] = cell.text
            c += cell.colspan
    if not grid:
        return []
    n_rows = max(r for r, _ in grid) + 1
    n_cols = max(c for _, c in grid) + 1
    return [[grid.get((r, c), "") for c in range(n_cols)] for r in range(n_rows)]


def header_similarity(a: list[str], b: list[str]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    ja, jb = "|".join(x.strip().lower() for x in a), "|".join(x.strip().lower() for x in b)
    return SequenceMatcher(None, ja, jb).ratio()


def merge_cross_page(tables: list[dict], threshold: float = 0.9) -> list[list[list[str]]]:
    """tables: [{"page": int, "grid": list[list[str]]}, ...]（已按页码排序）。
    相邻页的表格满足 页码衔接 且 （表头重复 或 列数一致且后表无表头）才拼接。
    表头重复时丢掉后表重复的表头行。"""
    merged: list[list[list[str]]] = []
    last_page = None
    for t in sorted(tables, key=lambda t: t["page"]):
        grid = t["grid"]
        if not grid:
            continue
        if merged and last_page is not None and t["page"] == last_page + 1 and len(grid[0]) == len(merged[-1][0]):
            if header_similarity(merged[-1][0], grid[0]) >= threshold:
                merged[-1].extend(grid[1:])
                last_page = t["page"]
                continue
            if not _looks_like_header(grid[0]):
                merged[-1].extend(grid)
                last_page = t["page"]
                continue
        merged.append([list(r) for r in grid])
        last_page = t["page"]
    return merged


def _looks_like_header(row: list[str]) -> bool:
    """表头行通常不含数字金额；数据行至少有一个数字格。"""
    return not any(re.search(r"\d", c) for c in row)


_UNIT = re.compile(r"^\s*([-+]?[\d,]*\.?\d+)\s*(%|％|万元|元|美元|USD|RMB|CNY|days?|天|个月|月|年|%)?\s*$", re.I)


def split_value_unit(raw: str) -> tuple[str, str]:
    """'1,200 万元' → ('1200', '万元')；不是数值则原样返回、单位为空。"""
    m = _UNIT.match(raw)
    if not m:
        return raw.strip(), ""
    return m.group(1).replace(",", ""), (m.group(2) or "")


def to_tuples(grid: list[list[str]]) -> list[tuple[str, str, str, str]]:
    """首行为表头，首列为行标签，其余格转成 (行, 列, 值, 单位)。
    保留“金额属于哪一行哪一列”的归属关系，不再是一堆孤立数字。"""
    if len(grid) < 2:
        return []
    header = grid[0]
    out = []
    for row in grid[1:]:
        label = row[0].strip()
        for col_idx in range(1, len(row)):
            raw = row[col_idx].strip()
            if not raw:
                continue
            value, unit = split_value_unit(raw)
            out.append((label, header[col_idx].strip(), value, unit))
    return out
