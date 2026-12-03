import json

import settings
from catalog import HITL_ROWS, SENTIMENT_ROWS, hitl_expected, hitl_input, sentiment_input
from lesson_prompts import NAMES, read_prompt, to_langfuse


def _existing_inputs(dataset) -> set[str]:
    found = set()
    for item in getattr(dataset, "items", []) or []:
        found.add(json.dumps(item.input, ensure_ascii=False, sort_keys=True))
    return found


def _upsert_prompt(langfuse, name: str, text: str) -> None:
    langfuse.create_prompt(
        name=name,
        type="text",
        prompt=to_langfuse(text),
        labels=["production"],
    )


def main() -> None:
    if not settings.langfuse_configured():
        raise SystemExit(
            "Нет ключей Langfuse. Заполните LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY и LANGFUSE_BASE_URL."
        )
    from langfuse import get_client

    langfuse = get_client()
    langfuse.auth_check()
    for name in NAMES:
        _upsert_prompt(langfuse, name, read_prompt(name))
        print(f"prompt {name}")

    for name, description in (
        ("sentiment-lesson", "19 фраз тональности из урока. expected_output — эталон is_positive."),
        ("hitl-lesson", "Запросы к графу с паузой. expected_output: should_clarify, human_answer, must_include."),
    ):
        try:
            langfuse.create_dataset(name=name, description=description)
        except Exception as exc:
            text = str(exc).lower()
            if not any(word in text for word in ("already exists", "409", "duplicate", "conflict")):
                raise
    sentiment = langfuse.get_dataset("sentiment-lesson")
    hitl = langfuse.get_dataset("hitl-lesson")
    sentiment_seen = _existing_inputs(sentiment)
    hitl_seen = _existing_inputs(hitl)

    for text, label in SENTIMENT_ROWS:
        payload = sentiment_input(text)
        key = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if key in sentiment_seen:
            continue
        langfuse.create_dataset_item(
            dataset_name="sentiment-lesson",
            input=payload,
            expected_output=label,
            metadata={"source": "lesson-aia-07"},
        )
    for row in HITL_ROWS:
        payload = hitl_input(row)
        key = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if key in hitl_seen:
            continue
        langfuse.create_dataset_item(
            dataset_name="hitl-lesson",
            input=payload,
            expected_output=hitl_expected(row),
            metadata={"source": "lesson-hitl-graph", "reflector_cycles": 1},
        )
    langfuse.flush()
    print("Датасеты sentiment-lesson и hitl-lesson готовы.")


if __name__ == "__main__":
    main()
