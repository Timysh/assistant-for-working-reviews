"""Загрузка базы знаний из CSV (альтернатива — экспорт из Google Таблицы в CSV)."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class KnowledgeRow:
    id: str
    category: str
    scenario: str
    sentiment: str
    typical_phrases: str
    response_template: str
    summary_example_note: str


def load_knowledge(path: Path) -> list[KnowledgeRow]:
    rows: list[KnowledgeRow] = []
    try:
        f = path.open(encoding="utf-8-sig", newline="")
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Не найден файл базы знаний: {path}. "
            "Положите CSV в папку data или проверьте путь."
        ) from exc
    with f:
        reader = csv.DictReader(f)
        for raw in reader:
            rows.append(
                KnowledgeRow(
                    id=raw.get("id", "").strip(),
                    category=raw.get("category", "").strip(),
                    scenario=raw.get("scenario", "").strip(),
                    sentiment=raw.get("sentiment", "").strip(),
                    typical_phrases=raw.get("typical_phrases", "").strip(),
                    response_template=raw.get("response_template", "").strip(),
                    summary_example_note=raw.get("summary_example_note", "").strip(),
                )
            )
    return rows


def knowledge_to_prompt_block(rows: list[KnowledgeRow], max_chars: int = 12000) -> str:
    """Текстовый блок для контекста модели (ограничение по размеру для длинных таблиц)."""
    lines: list[str] = []
    for r in rows:
        chunk = (
            f"[{r.id}] {r.category} | сценарий: {r.scenario} | тональность: {r.sentiment}\n"
            f"Типичные формулировки: {r.typical_phrases}\n"
            f"Шаблон ответа: {r.response_template}\n"
            f"Пример для сводки: {r.summary_example_note}\n"
        )
        lines.append(chunk)
    text = "\n---\n".join(lines)
    if len(text) > max_chars:
        return text[:max_chars] + "\n... [обрезано: увеличьте max_chars или сократите CSV]"
    return text


def find_matching_rows(rows: list[KnowledgeRow], keywords: list[str]) -> list[KnowledgeRow]:
    """Простое сопоставление по ключевым словам (без векторного поиска)."""
    if not keywords:
        return rows[:5]
    lowered = [k.lower() for k in keywords]
    scored: list[tuple[int, KnowledgeRow]] = []
    word_re = re.compile(r"[a-zA-Zа-яА-ЯёЁ]+")
    for r in rows:
        blob = " ".join(
            [r.category, r.scenario, r.typical_phrases, r.response_template]
        ).lower()
        blob_words = set(word_re.findall(blob))
        score = sum(1 for k in lowered if k in blob_words)
        if score:
            scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:8]] or rows[:5]
