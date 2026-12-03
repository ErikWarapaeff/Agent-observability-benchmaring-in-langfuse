import re
import time
import uuid

THREAD_LINE = re.compile(r"^thread_id:\s*([0-9a-fA-F-]{36})\s*$", re.MULTILINE)


def message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text") or part.get("content") or ""))
        return "\n".join(part for part in parts if part)
    if content is None:
        return ""
    return str(content)


def question_message(question: str, thread_id: str) -> str:
    return f"{question.rstrip()}\n\nthread_id: {thread_id}"


def interpret(messages: list[dict]) -> dict:
    assistant_at = None
    thread_id = None
    for index, message in enumerate(messages):
        if message.get("role") != "assistant":
            continue
        found = THREAD_LINE.findall(message_text(message.get("content")))
        if found:
            thread_id = found[-1]
            assistant_at = index

    last_user_at = None
    last_user = ""
    for index, message in enumerate(messages):
        content = message_text(message.get("content"))
        if message.get("role") == "user" and content.strip():
            last_user_at = index
            last_user = content

    if thread_id and assistant_at is not None and last_user_at is not None and last_user_at > assistant_at:
        return {"action": "resume", "thread_id": thread_id, "answer": last_user}
    if thread_id:
        return {"action": "wait", "thread_id": thread_id}
    return {"action": "start", "user_input": last_user}


def chat_completion(content: str, model: str) -> dict:
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


def chat_chunks(content: str, model: str) -> list[str]:
    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    first = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": content},
                "finish_reason": None,
            }
        ],
    }
    stop = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    import json

    return [
        f"data: {json.dumps(first, ensure_ascii=False)}\n\n",
        f"data: {json.dumps(stop, ensure_ascii=False)}\n\n",
        "data: [DONE]\n\n",
    ]
