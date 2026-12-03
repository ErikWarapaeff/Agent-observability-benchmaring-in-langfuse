import os

from dotenv import load_dotenv

load_dotenv()

if os.getenv("LANGFUSE_BASE_URL") and not os.getenv("LANGFUSE_HOST"):
    os.environ["LANGFUSE_HOST"] = os.environ["LANGFUSE_BASE_URL"]

BASE_URL = "https://foundation-models.api.cloud.ru/v1"
LESSON_MODEL = "GigaChat/GigaChat-3-Pro"
GIGACHAT_MODELS = (
    "GigaChat/GigaChat-3-Pro",
    "ai-sage/GigaChat3-10B-A1.8B",
    "ai-sage/GigaChat3.5-432B-A28B",
)


def use_stub() -> bool:
    return os.getenv("USE_STUB") == "1"


def langfuse_configured() -> bool:
    return bool(
        os.getenv("LANGFUSE_PUBLIC_KEY")
        and os.getenv("LANGFUSE_SECRET_KEY")
        and (os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST"))
    )


def lesson_token() -> str:
    return os.getenv("LESSON_API_TOKEN", "")
