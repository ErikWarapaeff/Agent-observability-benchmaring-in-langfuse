import json
import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import settings
from agent import THREADS, resume_turn, start_turn
from dialogue import chat_chunks, chat_completion, interpret, question_message
from judge import dumps_done
from settings import LESSON_MODEL
from signature import verify_langfuse_signature

app = FastAPI(title="LangGraph HITL app")


class InPayload(BaseModel):
    user_input: str
    reflector_cycles: int = 1
    thread_id: str
    model: str | None = None


class ResumePayload(BaseModel):
    thread_id: str
    answer: str


def _check_token(authorization: str | None) -> None:
    token = settings.lesson_token()
    if not token:
        return
    if authorization != f"Bearer {token}":
        raise HTTPException(status_code=401, detail="Нужен заголовок Authorization: Bearer <LESSON_API_TOKEN>")


def _ndjson(turn, done: str | None = None):
    lines = [json.dumps(event, ensure_ascii=False) + "\n" for event in turn.events]
    if turn.error:
        lines.append(json.dumps({"error": turn.error}, ensure_ascii=False) + "\n")
    elif done:
        lines.append(done + "\n")
    return "".join(lines)


def _done_line(turn) -> str | None:
    if turn.error or turn.interrupted or not turn.final_answer:
        return None
    return dumps_done(turn.final_answer, turn.answer_quality or 0.0, turn.judge_comment or "")


@app.post("/stream")
def stream(payload: InPayload, request: Request):
    _check_token(request.headers.get("authorization"))
    turn = start_turn(
        payload.user_input,
        thread_id=payload.thread_id,
        model=payload.model,
        reflector_cycles=payload.reflector_cycles,
    )
    body = _ndjson(turn, _done_line(turn))
    return StreamingResponse(iter([body]), media_type="application/x-ndjson")


@app.post("/resume")
def resume(payload: ResumePayload, request: Request):
    _check_token(request.headers.get("authorization"))
    turn = resume_turn(payload.thread_id, payload.answer)
    body = _ndjson(turn, _done_line(turn))
    return StreamingResponse(iter([body]), media_type="application/x-ndjson")


class ChatRequest(BaseModel):
    model: str = LESSON_MODEL
    messages: list[dict] = Field(default_factory=list)
    stream: bool = False


def _reply(model: str, messages: list[dict]) -> str:
    decision = interpret(messages)
    if decision["action"] == "wait":
        saved = THREADS.get(decision["thread_id"]) or {}
        question = saved.get("question") or "Граф ждёт ответ."
        return question_message(question, decision["thread_id"])
    if decision["action"] == "resume":
        turn = resume_turn(decision["thread_id"], decision["answer"])
    else:
        if not decision["user_input"]:
            raise HTTPException(status_code=400, detail="В сообщениях нет реплики пользователя")
        turn = start_turn(decision["user_input"], model=model)
    if turn.error:
        raise HTTPException(status_code=502, detail=turn.error)
    if turn.interrupted:
        return question_message(turn.question or "", turn.thread_id)
    return turn.final_answer or ""


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    _check_token(request.headers.get("authorization"))
    body = ChatRequest.model_validate(await request.json())
    content = _reply(body.model, body.messages)
    if body.stream:
        return StreamingResponse(
            iter(chat_chunks(content, body.model)),
            media_type="text/event-stream",
        )
    return chat_completion(content, body.model)


@app.post("/experiment")
async def experiment(request: Request):
    raw = await request.body()
    secret = os.environ.get("LANGFUSE_WEBHOOK_SECRET", "")
    header = request.headers.get("x-langfuse-signature")
    if secret:
        if not header or not verify_langfuse_signature(raw.decode("utf-8"), header, secret):
            raise HTTPException(status_code=401, detail="Неверная подпись Langfuse")
    try:
        body = json.loads(raw or b"{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Тело вебхука не JSON") from exc

    import threading

    from experiment import run_from_webhook

    def _run() -> None:
        try:
            run_from_webhook(body)
        except Exception:
            logging.exception("Прогон датасета остановился")

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True}
