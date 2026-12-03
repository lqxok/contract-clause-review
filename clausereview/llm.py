"""OpenAI 兼容接口（DeepSeek 等）的抽取器：分块 → 一次问完所有类别 → 原文回查。

  * 长合同按字符数分块并带重叠，块内偏移换算回全文；回查在全文上做，重复命中会去重。
  * 模型只被要求“逐字摘录”，摘录文本必须回查通过才进入结果（grounded），否则丢弃并计数。
  * 响应按 (模型, 提示版本, 块内容) 哈希缓存到磁盘：中断可续跑，重复评测不重复花钱。
  * key 只从环境变量读取，不落盘、不进仓库。
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx

from .grounding import ground
from .schema import Clause, Document

PROMPT_VERSION = "v1"
CHUNK_CHARS = 24000
OVERLAP_CHARS = 1500

SYSTEM_V1 = (
    "You are a contract review assistant. Given a passage of a commercial contract and a list of clause "
    "categories (with descriptions), find the text in the passage that belongs to each category.\n"
    "Rules:\n"
    "1. Copy text VERBATIM from the passage. Never paraphrase, translate or merge separate parts.\n"
    "2. Each excerpt should be the smallest clause or sentence that fully expresses the category "
    "(for names/dates, just the name/date).\n"
    "3. Only include categories that are actually present in this passage; omit the rest.\n"
    "4. Reply with a single JSON object: {\"<category>\": [\"<excerpt>\", ...], ...}. No other text."
)

# v2 针对 102 份 CUAD 实测中暴露的高误报 / 高漏检类别补充了正反例约束：
#   - 抑制高误报：Post-Termination Services / Third Party Beneficiary / Uncapped Liability / Price Restrictions / Volume Restriction
#   - 提高召回：Minimum Commitment / Rofr/Rofo/Rofn / Cap On Liability
SYSTEM_V2 = (
    SYSTEM_V1
    + "\nPrecision & Recall Guidelines:\n"
    "- Be strict on absence: do NOT tag general boilerplate, standard 'no third-party beneficiaries' disclaimers, "
    "or ordinary pricing/fee schedules as 'Third Party Beneficiary', 'Price Restrictions', or 'Volume Restriction'.\n"
    "- 'Post-Termination Services': only extract obligations to provide transition/wind-down services AFTER termination, not general termination notice or survival clauses.\n"
    "- 'Uncapped Liability': only extract explicit carve-outs where liability is unlimited/uncapped, not standard indemnity or liability caps.\n"
    "- 'Minimum Commitment' & 'Rofr/Rofo/Rofn': look carefully for minimum purchase/royalty obligations and right-of-first-refusal/offer/negotiation clauses."
)

SYSTEM = SYSTEM_V1  # 向后兼容
PROMPTS = {"v1": SYSTEM_V1, "v2": SYSTEM_V2}


def load_descriptions(csv_path: str | Path) -> dict[str, str]:
    """读取 CUAD 的 category_descriptions.csv → {类别: 描述}。"""
    out: dict[str, str] = {}
    with open(csv_path, encoding="utf-8", newline="") as f:
        for row in list(csv.reader(f))[1:]:
            if len(row) >= 2:
                name = row[0].removeprefix("Category:").strip().split(" (")[0].strip()
                out[name] = row[1].removeprefix("Description:").strip()
    return out


def chunk(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[tuple[int, str]]:
    if len(text) <= size:
        return [(0, text)]
    out, pos = [], 0
    while pos < len(text):
        end = min(len(text), pos + size)
        if end < len(text):  # 尽量在换行处断开
            nl = text.rfind("\n", pos + size // 2, end)
            end = nl + 1 if nl > 0 else end
        out.append((pos, text[pos:end]))
        if end >= len(text):
            break
        pos = max(end - overlap, pos + 1)
    return out


class OpenAICompatExtractor:
    def __init__(self, model: str = "deepseek-flash", base_url: str = "https://api.deepseek.com",
                 descriptions: dict[str, str] | None = None, cache_dir: str | Path = ".cache/llm",
                 api_key_env: str = "CLAUSEREVIEW_API_KEY", timeout: float = 300.0, max_retries: int = 3,
                 prompt_version: str = PROMPT_VERSION, api_key: str | None = None):
        if prompt_version not in PROMPTS:
            raise ValueError(f"unknown prompt_version: {prompt_version}")
        self.model, self.base_url = model, base_url.rstrip("/")
        self.descriptions = descriptions or {}
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.api_key_env, self.timeout, self.max_retries = api_key_env, timeout, max_retries
        self._api_key = api_key
        self.prompt_version = prompt_version
        self.system_prompt = PROMPTS[prompt_version]
        self.stats = {"calls": 0, "cache_hits": 0, "ungrounded": 0, "clauses": 0,
                      "prompt_tokens": 0, "completion_tokens": 0, "bad_json": 0}
        self._lock = threading.Lock()

    def _bump(self, **kw):
        with self._lock:
            for k, v in kw.items():
                self.stats[k] += v

    def _user_prompt(self, passage: str, categories: list[str]) -> str:
        cats = "\n".join(f"- {c}: {self.descriptions.get(c, '')}".rstrip(": ") for c in categories)
        return f"Categories:\n{cats}\n\nPassage:\n\"\"\"\n{passage}\n\"\"\""

    def _call(self, passage: str, categories: list[str]) -> dict:
        user = self._user_prompt(passage, categories)
        key = hashlib.sha256(f"{self.prompt_version}|{self.model}|{self.system_prompt}|{user}".encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            self._bump(cache_hits=1)
            return json.loads(path.read_text(encoding="utf-8"))
        api_key = self._api_key or os.environ.get(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"set {self.api_key_env} in the environment")
        body = {"model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": user}]}
        last_err = None
        for attempt in range(self.max_retries):
            try:
                r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout,
                               headers={"Authorization": f"Bearer {api_key}"})
                r.raise_for_status()
                data = r.json()
                usage = data.get("usage", {})
                self._bump(calls=1, prompt_tokens=usage.get("prompt_tokens", 0),
                           completion_tokens=usage.get("completion_tokens", 0))
                content = data["choices"][0]["message"]["content"] or "{}"
                try:
                    parsed = json.loads(content)
                except json.JSONDecodeError:
                    self._bump(bad_json=1)
                    parsed = {}
                if not isinstance(parsed, dict):
                    parsed = {}
                path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
                return parsed
            except (httpx.HTTPError, KeyError) as e:
                last_err = e
                time.sleep(2 ** attempt * 2)
        raise RuntimeError(f"LLM call failed after {self.max_retries} tries: {last_err}")

    def extract(self, doc: Document, categories: list[str]) -> list[Clause]:
        seen: set[tuple[str, int, int]] = set()
        out: list[Clause] = []
        for _, passage in chunk(doc.text):
            result = self._call(passage, categories)
            for cat, excerpts in result.items():
                if cat not in categories:
                    continue
                if isinstance(excerpts, str):
                    excerpts = [excerpts]
                for text in excerpts if isinstance(excerpts, list) else []:
                    if not isinstance(text, str) or not text.strip():
                        continue
                    c = ground(Clause(category=cat, text=text, start=0, end=0), doc.text)
                    if not c.grounded:
                        self._bump(ungrounded=1)
                        continue
                    if (cat, c.start, c.end) in seen:
                        continue
                    seen.add((cat, c.start, c.end))
                    out.append(c)
        self._bump(clauses=len(out))
        return out
