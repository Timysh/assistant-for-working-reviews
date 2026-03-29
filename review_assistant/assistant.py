"""Оркестрация: классификация, ответы, сводки."""

from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI

from review_assistant.client import complete_json, complete_text
from review_assistant.config import KNOWLEDGE_CSV, OPENAI_MODEL
from review_assistant.knowledge import (
    KnowledgeRow,
    find_matching_rows,
    knowledge_to_prompt_block,
    load_knowledge,
)
from review_assistant.prompts_inline import SYSTEM_ASSISTANT


def _extract_keywords(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Zа-яА-ЯёЁ]{3,}", text.lower())
    stop = {
        "этот",
        "этого",
        "чтобы",
        "когда",
        "очень",
        "просто",
        "будет",
        "есть",
        "если",
        "все",
        "всё",
    }
    return [w for w in words if w not in stop][:12]


def build_knowledge_context(rows: list[KnowledgeRow], review_text: str) -> str:
    kw = _extract_keywords(review_text)
    picked = find_matching_rows(rows, kw)
    block = knowledge_to_prompt_block(picked)
    return block


def build_knowledge_context_for_batch(rows: list[KnowledgeRow], reviews: list[str]) -> str:
    """Подбор фрагментов базы по объединённому тексту нескольких отзывов (как для одного длинного текста)."""
    joined = "\n".join(r.strip() for r in reviews if r.strip())
    return build_knowledge_context(rows, joined)


CLASSIFY_SYSTEM = """Ты классификатор отзывов. Ответь ТОЛЬКО JSON со схемой:
{
  "sentiment": "позитивный|негативный|нейтральный|смешанный",
  "topic": "краткая тема одной строкой на русском",
  "scenario": "жалоба|благодарность|предложение|не_относится_к_продукту|требует_уточнения",
  "confidence": 0.0-1.0,
  "short_summary": "одно предложение"
}"""


def classify_review(client: OpenAI, review_text: str, model: str | None = None) -> dict[str, Any]:
    user = f"Отзыв:\n{review_text.strip()}"
    raw = complete_json(client, CLASSIFY_SYSTEM, user, model=model or OPENAI_MODEL)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        snippet = raw[:400] + ("..." if len(raw) > 400 else "")
        raise RuntimeError(
            f"Модель вернула невалидный JSON при классификации: {exc!s}. Фрагмент: {snippet!r}"
        ) from exc


def draft_reply(
    client: OpenAI,
    review_text: str,
    knowledge_block: str,
    model: str | None = None,
) -> str:
    user = (
        "База знаний (фрагменты):\n"
        f"{knowledge_block}\n\n"
        "Напиши черновик ответа клиенту на этот отзыв. Не публикуй от имени компании — это текст для сотрудника.\n\n"
        f"Отзыв:\n{review_text.strip()}"
    )
    return complete_text(client, SYSTEM_ASSISTANT, user, model=model, temperature=0.4)


def analytics_report_for_sheet(
    client: OpenAI,
    review_text: str,
    classification: dict[str, Any],
    draft_reply: str,
    model: str | None = None,
) -> str:
    """Краткий аналитический отчёт для строки в Google Таблице (руководитель / аналитика)."""
    user = (
        "Сформируй краткий аналитический отчёт для руководителя (5–7 предложений на русском): "
        "выводы по тональности и теме, возможные риски, рекомендуемые действия. "
        "Укажи, что при тестовых данных формулировка условная.\n\n"
        f"Классификация (JSON):\n{json.dumps(classification, ensure_ascii=False)}\n\n"
        f"Черновик ответа сотруднику:\n{draft_reply.strip()}\n\n"
        f"Исходный отзыв:\n{review_text.strip()}"
    )
    return complete_text(client, SYSTEM_ASSISTANT, user, model=model, temperature=0.35)


def analytics_summary(
    client: OpenAI,
    reviews: list[str],
    knowledge_block: str,
    model: str | None = None,
) -> str:
    joined = "\n---\n".join(f"[{i+1}] {r.strip()}" for i, r in enumerate(reviews))
    user = (
        "База знаний (для контекста шаблонов):\n"
        f"{knowledge_block}\n\n"
        "Сделай краткую сводку по списку отзывов: распределение по темам и тональности, "
        "повторяющиеся проблемы, 3 рекомендации для бизнеса. Укажи, что данные тестовые/демонстрационные.\n\n"
        f"Отзывы:\n{joined}"
    )
    return complete_text(client, SYSTEM_ASSISTANT, user, model=model, temperature=0.35)


def run_pipeline(
    client: OpenAI,
    review_text: str,
    rows: list[KnowledgeRow],
) -> dict[str, Any]:
    kb = build_knowledge_context(rows, review_text)
    classification = classify_review(client, review_text)
    reply = draft_reply(client, review_text, kb)
    return {
        "classification": classification,
        "knowledge_snippet_used": kb[:2000] + ("..." if len(kb) > 2000 else ""),
        "draft_reply": reply,
    }


def load_rows() -> list[KnowledgeRow]:
    return load_knowledge(KNOWLEDGE_CSV)
