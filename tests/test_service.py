import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from dialogue import interpret, question_message
from experiment import run_hitl_local, run_sentiment_local, summarize_hitl
from lesson_prompts import to_langfuse
from signature import verify_langfuse_signature


def test_langfuse_braces_are_doubled_once():
    assert to_langfuse("Запрос:\n{user_query}") == "Запрос:\n{{user_query}}"
    assert to_langfuse("Уже {{user_query}}") == "Уже {{user_query}}"


def test_dialogue_reads_text_parts():
    decision = interpret(
        [{"role": "user", "content": [{"type": "text", "text": "Напиши сказку"}]}]
    )
    assert decision["action"] == "start"
    assert decision["user_input"] == "Напиши сказку"


def test_dialogue_resume_uses_the_message_after_the_question():
    thread = "12345678-1234-1234-1234-123456789abc"
    question = question_message("Какой сюжет?", thread)
    decision = interpret(
        [
            {"role": "user", "content": "Напиши сказку"},
            {"role": "assistant", "content": question},
            {"role": "user", "content": "Про гнома Гигасика"},
        ]
    )
    assert decision == {
        "action": "resume",
        "thread_id": thread,
        "answer": "Про гнома Гигасика",
    }


def test_hitl_stub_asks_on_time_and_keeps_phrases():
    summary = run_hitl_local()
    assert summary["schema_errors"] == 0
    assert summary["f1"] == 1.0
    assert summary["pass_at_1"] == 1.0
    assert summary["mean_answer_quality"] == 1.0


def test_sentiment_stub_report():
    summary = run_sentiment_local()
    assert round(summary["f1"], 2) == 0.84
    assert summary["schema_errors"] == 0


def test_schema_error_does_not_erase_other_rows():
    summary = summarize_hitl(
        [
            {
                "asked": True,
                "should_clarify": True,
                "final_ok": True,
                "asked_correctly": True,
                "answer_quality": 1.0,
                "error": None,
            },
            {
                "asked": False,
                "should_clarify": True,
                "final_ok": False,
                "asked_correctly": False,
                "answer_quality": 0.0,
                "error": "нет tool_calls",
            },
        ]
    )
    assert summary["schema_errors"] == 1
    assert summary["items"] == 2
    assert summary["precision"] == 1.0
    assert summary["pass_at_1"] == 0.5


def test_stream_then_resume_and_chat():
    client = TestClient(app())
    started = client.post(
        "/stream",
        json={
            "user_input": "Напиши сказку",
            "reflector_cycles": 1,
            "thread_id": "letter-1",
            "model": "GigaChat/GigaChat-3-Pro",
        },
    )
    assert started.status_code == 200
    events = [json.loads(line) for line in started.text.splitlines() if line]
    assert any("__interrupt__" in event for event in events)
    resumed = client.post("/resume", json={"thread_id": "letter-1", "answer": "Про гнома Гигасика и зло"})
    done = [json.loads(line) for line in resumed.text.splitlines() if line][-1]
    assert done["done"] is True
    assert done["answer_quality"] == 1.0
    assert "Гигасик" in done["final_answer"]

    first = client.post(
        "/v1/chat/completions",
        json={"model": "ai-sage/GigaChat3-10B-A1.8B", "messages": [{"role": "user", "content": "Придумай историю"}]},
    )
    assert first.status_code == 200
    content = first.json()["choices"][0]["message"]["content"]
    assert "thread_id:" in content
    second = client.post(
        "/v1/chat/completions",
        json={
            "model": "ai-sage/GigaChat3-10B-A1.8B",
            "stream": True,
            "messages": [
                {"role": "user", "content": "Придумай историю"},
                {"role": "assistant", "content": content},
                {"role": "user", "content": "Про светлячков в лесу"},
            ],
        },
    )
    assert second.status_code == 200
    assert "светляч" in second.text


def test_webhook_signature():
    secret = "lf-whsec_test"
    raw = '{"datasetName":"hitl-lesson","payload":"{\\"model\\":\\"all\\"}"}'
    timestamp = "1720701136"
    digest = hmac.new(secret.encode(), f"{timestamp}.{raw}".encode(), hashlib.sha256).hexdigest()
    header = f"t={timestamp},v1={digest}"
    assert verify_langfuse_signature(raw, header, secret)
    assert not verify_langfuse_signature(raw + " ", header, secret)


def app():
    from app import app as fastapi_app

    return fastapi_app
