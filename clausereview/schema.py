"""结构化条款清单的数据模型。每条抽取结果都带原文区间，便于法务回查。"""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class Clause(BaseModel):
    category: str
    text: str
    start: int = Field(ge=0, description="在原文中的起始字符偏移")
    end: int = Field(ge=0, description="结束偏移（不含）")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    grounded: bool = False  # 写入前是否通过原文回查

    @model_validator(mode="after")
    def _span_order(self):
        if self.end < self.start:
            raise ValueError("end must be >= start")
        return self


class Document(BaseModel):
    doc_id: str
    text: str
