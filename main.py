"""
Точка входа: интерактивное меню ассистента по отзывам.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from typing import TypeVar

from openai import APIError

from review_assistant.assistant import (
    analytics_summary,
    build_knowledge_context,
    build_knowledge_context_for_batch,
    classify_review,
    draft_reply,
    load_rows,
    run_pipeline,
)
from review_assistant.client import get_client
from review_assistant.config import KNOWLEDGE_CSV
from review_assistant.knowledge import knowledge_to_prompt_block

T = TypeVar("T")


def _ensure_utf8_stdio() -> None:
    """Корректный вывод кириллицы в консоли Windows (PowerShell/cmd)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (OSError, ValueError, AttributeError):
                pass


DEMO_REVIEW = """Заказ №TEST-1001. Курьер привёз коробку мятой, наушники не включаются.
Очень расстроен, жду замену или возврат."""


def _print_help() -> None:
    print(
        """
Команды:
  1 — Классифицировать отзыв (ввод текста; пустая строка — конец)
  2 — Черновик ответа (ввод текста; пустая строка — конец)
  3 — Полный конвейер: классификация + черновик (ввод; пустая строка — конец)
  4 — Сводка по нескольким отзывам (пустая строка после последнего — конец ввода)
  5 — Показать фрагмент базы знаний из CSV
  6 — Демо на готовом тестовом отзыве
  h — справка
  q — выход
""".strip()
    )


def read_multiline_review(lead: str) -> str:
    """Читает отзыв до пустой строки (поддержка многострочной вставки). Первая пустая строка — отмена."""
    print(lead)
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if not line.strip():
            if not lines:
                return ""
            break
        lines.append(line)
    return "\n".join(lines).strip()


def _try_api(action: str, fn: Callable[[], T]) -> T | None:
    try:
        return fn()
    except APIError as e:
        print(f"Ошибка OpenAI API ({action}): {e}")
    except RuntimeError as e:
        print(str(e))
    return None


def main() -> None:
    _ensure_utf8_stdio()
    print("ИИ-ассистент по отзывам (OpenAI).\n")
    try:
        client = get_client()
    except RuntimeError as e:
        print(str(e))
        sys.exit(1)

    try:
        rows = load_rows()
    except FileNotFoundError as e:
        print(str(e))
        sys.exit(1)

    print(f"Загружена база знаний: {KNOWLEDGE_CSV} ({len(rows)} строк).\n")
    _print_help()

    while True:
        cmd = input("\nКоманда [h=справка]: ").strip().lower()
        if cmd in ("q", "quit", "выход"):
            break
        if cmd in ("h", "help", "?"):
            _print_help()
            continue

        if cmd == "1":
            text = read_multiline_review(
                "Текст отзыва (несколько строк допустимо; пустая строка — завершить ввод):"
            )
            if not text:
                continue
            result = _try_api("классификация", lambda: classify_review(client, text))
            if result is not None:
                print(json.dumps(result, ensure_ascii=False, indent=2))

        elif cmd == "2":
            text = read_multiline_review(
                "Текст отзыва (несколько строк допустимо; пустая строка — завершить ввод):"
            )
            if not text:
                continue
            kb = build_knowledge_context(rows, text)
            reply = _try_api("черновик ответа", lambda: draft_reply(client, text, kb))
            if reply is not None:
                print("\n--- Черновик ответа ---\n")
                print(reply)

        elif cmd == "3":
            text = read_multiline_review(
                "Текст отзыва (несколько строк допустимо; пустая строка — завершить ввод):"
            )
            if not text:
                continue
            out = _try_api("конвейер", lambda: run_pipeline(client, text, rows))
            if out is not None:
                print("\n--- Классификация ---\n")
                print(json.dumps(out["classification"], ensure_ascii=False, indent=2))
                print("\n--- Черновик ответа ---\n")
                print(out["draft_reply"])

        elif cmd == "4":
            print("Вводите отзывы по одному; пустая строка — завершить.")
            batch: list[str] = []
            while True:
                line = input(f"Отзыв {len(batch)+1}: ").strip()
                if not line:
                    break
                batch.append(line)
            if not batch:
                continue
            kb = build_knowledge_context_for_batch(rows, batch)
            summary = _try_api("сводка", lambda: analytics_summary(client, batch, kb))
            if summary is not None:
                print("\n--- Сводка ---\n")
                print(summary)

        elif cmd == "5":
            print(knowledge_to_prompt_block(rows))

        elif cmd == "6":
            print("Тестовый отзыв:\n", DEMO_REVIEW)
            out = _try_api("демо", lambda: run_pipeline(client, DEMO_REVIEW, rows))
            if out is not None:
                print("\n--- Классификация ---\n")
                print(json.dumps(out["classification"], ensure_ascii=False, indent=2))
                print("\n--- Черновик ответа ---\n")
                print(out["draft_reply"])

        else:
            print("Неизвестная команда. Введите h для справки.")


def run_demo_once() -> None:
    _ensure_utf8_stdio()
    client = get_client()
    rows = load_rows()
    print("Тестовый отзыв:\n", DEMO_REVIEW)
    out = run_pipeline(client, DEMO_REVIEW, rows)
    print("\n--- Классификация ---\n")
    print(json.dumps(out["classification"], ensure_ascii=False, indent=2))
    print("\n--- Черновик ответа ---\n")
    print(out["draft_reply"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ассистент по отзывам (OpenAI)")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Один прогон демо без интерактивного меню (нужен OPENAI_API_KEY)",
    )
    args = parser.parse_args()
    if args.demo:
        try:
            run_demo_once()
        except FileNotFoundError as e:
            print(str(e))
            sys.exit(1)
        except RuntimeError as e:
            print(str(e))
            sys.exit(1)
        except APIError as e:
            print(f"Ошибка OpenAI API: {e}")
            sys.exit(1)
    else:
        main()
