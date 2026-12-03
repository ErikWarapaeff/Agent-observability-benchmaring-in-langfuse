import re
from pathlib import Path

from settings import langfuse_configured

ROOT = Path(__file__).resolve().parent
PROMPT_DIR = ROOT / "prompts"

NAMES = {
    "hitl-need": "hitl_need.txt",
    "cot": "cot.txt",
    "discriminator": "discriminator.txt",
    "generator": "generator.txt",
    "sentiment": "sentiment.txt",
    "answer-quality": "answer_quality.txt",
}


def read_prompt(name: str) -> str:
    return (PROMPT_DIR / NAMES[name]).read_text(encoding="utf-8")


def to_langfuse(text: str) -> str:
    return re.sub(
        r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})",
        r"{{\1}}",
        text,
    )


def sentiment_system() -> str:
    text = read_prompt("sentiment")
    marker = "Сообщение пользователя:"
    if marker in text:
        text = text.split(marker, 1)[0]
    return text.strip()


def render_local(name: str, **variables: str) -> str:
    return read_prompt(name).format(**variables)


def render(name: str, **variables: str) -> tuple[str, object | None]:
    """Возвращает текст промпта и объект Langfuse, если он доступен."""
    client = _langfuse_prompt(name)
    if client is not None:
        compiled = client.compile(**variables)
        if isinstance(compiled, list):
            compiled = "\n".join(
                message.get("content", "") for message in compiled if isinstance(message, dict)
            )
        return str(compiled), client
    return render_local(name, **variables), None


def _langfuse_prompt(name: str):
    if not langfuse_configured():
        return None
    try:
        from langfuse import get_client

        return get_client().get_prompt(name, label="production")
    except Exception:
        return None
