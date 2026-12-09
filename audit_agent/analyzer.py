"""Анализ документа через Claude API с веб-поиском для проверки стандартов."""

from __future__ import annotations

import base64
import json
import logging
import re
from dataclasses import dataclass, field

from .config import Config
from .document import PDF, Document
from .prompts import REPAIR_INSTRUCTION, SYSTEM_PROMPT, USER_INSTRUCTION

log = logging.getLogger(__name__)

_RESULT_RE = re.compile(r"<result>\s*(\{.*\})\s*</result>", re.DOTALL)


@dataclass
class Standard:
    code: str
    title: str
    confirmed: bool


@dataclass
class Issue:
    location: str
    quote: str
    problem: str
    variants: list[str]
    rationale: str
    standards: list[Standard]
    also_wording: bool = False


@dataclass
class AuditResult:
    group_a: list[Issue] = field(default_factory=list)
    group_b: list[Issue] = field(default_factory=list)
    partial_read: bool = False
    partial_note: str = ""


def _issue(raw: dict) -> Issue:
    standards = []
    for s in raw.get("standards") or []:
        confirmed = bool(s.get("confirmed"))
        standards.append(
            Standard(
                # Неподтверждённый номер не выводим, чтобы не распространять выдуманные ссылки
                code=str(s.get("code") or "").strip() if confirmed else "",
                title=str(s.get("title") or "").strip(),
                confirmed=confirmed,
            )
        )
    return Issue(
        location=str(raw.get("location") or "").strip(),
        quote=str(raw.get("quote") or "").strip(),
        problem=str(raw.get("problem") or "").strip(),
        variants=[str(v).strip() for v in raw.get("variants") or [] if str(v).strip()],
        rationale=str(raw.get("rationale") or "").strip(),
        standards=standards,
        also_wording=bool(raw.get("also_wording")),
    )


def parse_result(text: str) -> AuditResult:
    """Достаёт JSON из блока <result> и превращает его в AuditResult."""
    matches = _RESULT_RE.findall(text)
    if not matches:
        raise ValueError("В ответе нет блока <result> с JSON")
    data = json.loads(matches[-1])
    return AuditResult(
        group_a=[_issue(i) for i in data.get("group_a") or []],
        group_b=[_issue(i) for i in data.get("group_b") or []],
        partial_read=bool(data.get("partial_read")),
        partial_note=str(data.get("partial_note") or "").strip(),
    )


def _content_blocks(doc: Document) -> list[dict]:
    blocks: list[dict] = []
    if doc.attachment:
        media_type, data = doc.attachment
        source = {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}
        if media_type == PDF:
            blocks.append({"type": "document", "source": source, "title": doc.name})
        else:
            blocks.append({"type": "image", "source": source})
    if doc.text:
        blocks.append({"type": "text", "text": f'<document name="{doc.name}">\n{doc.text}\n</document>'})
    blocks.append({"type": "text", "text": USER_INSTRUCTION.format(name=doc.name)})
    return blocks


def _final_text(message) -> str:
    return "".join(getattr(b, "text", "") for b in message.content if getattr(b, "type", "") == "text")


class Analyzer:
    def __init__(self, cfg: Config):
        import anthropic

        self.cfg = cfg
        self.client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)
        self.tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": cfg.web_search_max_uses}]

    def _call(self, messages: list[dict]):
        # Сервер может приостановить длинный ход с веб-поиском (pause_turn) — продолжаем его
        for _ in range(8):
            with self.client.messages.stream(
                model=self.cfg.model,
                max_tokens=self.cfg.max_tokens,
                system=SYSTEM_PROMPT,
                tools=self.tools,
                messages=messages,
            ) as stream:
                message = stream.get_final_message()
            if message.stop_reason != "pause_turn":
                break
            messages = messages + [{"role": "assistant", "content": message.content}]
        if message.stop_reason == "max_tokens":
            raise RuntimeError("Ответ модели обрезан по max_tokens; увеличьте CLAUDE_MAX_TOKENS")
        return messages, message

    def analyze(self, doc: Document) -> AuditResult:
        messages = [{"role": "user", "content": _content_blocks(doc)}]
        messages, message = self._call(messages)
        text = _final_text(message)
        try:
            result = parse_result(text)
        except (ValueError, json.JSONDecodeError) as exc:
            log.warning("Не удалось разобрать ответ (%s), прошу модель повторить JSON", exc)
            messages = messages + [
                {"role": "assistant", "content": message.content},
                {"role": "user", "content": REPAIR_INSTRUCTION},
            ]
            _, message = self._call(messages)
            result = parse_result(_final_text(message))

        if doc.partial:
            result.partial_read = True
        notes = [n for n in [result.partial_note, *doc.notes] if n]
        result.partial_note = " ".join(dict.fromkeys(notes))
        return result
