"""Клиент OpenAI API."""

from __future__ import annotations

from openai import OpenAI

from review_assistant.config import OPENAI_API_KEY, OPENAI_MODEL


def get_client() -> OpenAI:
    if not OPENAI_API_KEY or OPENAI_API_KEY.startswith("sk-your"):
        raise RuntimeError(
            "Задайте OPENAI_API_KEY в файле .env (скопируйте из .env.example)."
        )
    return OpenAI(api_key=OPENAI_API_KEY)


def complete_json(
    client: OpenAI,
    system: str,
    user: str,
    model: str | None = None,
) -> str:
    m = model or OPENAI_MODEL
    resp = client.chat.completions.create(
        model=m,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.3,
    )
    choice = resp.choices[0].message.content
    if not choice:
        raise RuntimeError("Пустой ответ от модели")
    return choice


def complete_text(
    client: OpenAI,
    system: str,
    user: str,
    model: str | None = None,
    temperature: float = 0.5,
) -> str:
    m = model or OPENAI_MODEL
    resp = client.chat.completions.create(
        model=m,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
    )
    choice = resp.choices[0].message.content
    if not choice:
        raise RuntimeError("Пустой ответ от модели")
    return choice
