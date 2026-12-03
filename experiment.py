import json

from catalog import SENTIMENT_ROWS, read_dataset
from metrics import confusion, mean_pass_at_1, phrases_present
from settings import GIGACHAT_MODELS, LESSON_MODEL


def _jsonish(value):
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    if text[:1] in "[{":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return value
    return value


def _as_bool(value) -> bool:
    parsed = _jsonish(value)
    if isinstance(parsed, bool):
        return parsed
    if isinstance(parsed, str):
        return parsed.strip().lower() == "true"
    return bool(parsed)


def _hitl_fields(row: dict) -> tuple[dict, dict]:
    if "input" in row:
        payload = _jsonish(row["input"])
        expected = _jsonish(row["expected_output"])
        if not isinstance(payload, dict):
            payload = {"user_input": str(payload), "reflector_cycles": 1}
        if not isinstance(expected, dict):
            expected = {}
        expected = dict(expected)
        expected["should_clarify"] = _as_bool(expected.get("should_clarify"))
        return payload, expected
    return (
        {"user_input": row["user_input"], "reflector_cycles": 1},
        {
            "should_clarify": row["should_clarify"],
            "human_answer": row["human_answer"],
            "must_include": row["must_include"],
        },
    )


def run_hitl_row(row: dict, model: str, publish_score: bool = False) -> dict:
    from agent import resume_turn, start_turn

    payload, expected = _hitl_fields(row)
    first = start_turn(
        payload["user_input"],
        model=model,
        reflector_cycles=int(payload.get("reflector_cycles") or 1),
        publish_score=publish_score,
    )
    asked = bool(first.interrupted)
    error = first.error
    final_answer = first.final_answer or ""
    quality = first.answer_quality
    comment = first.judge_comment
    if asked and not error:
        second = resume_turn(
            first.thread_id,
            expected.get("human_answer") or "",
            publish_score=publish_score,
        )
        error = second.error
        final_answer = second.final_answer or ""
        quality = second.answer_quality
        comment = second.judge_comment
    final_ok = False
    asked_correctly = False
    if not error:
        asked_correctly = asked == bool(expected["should_clarify"])
        final_ok = phrases_present(final_answer, expected.get("must_include") or [])
    return {
        "asked": asked,
        "should_clarify": bool(expected["should_clarify"]),
        "final_answer": final_answer,
        "final_ok": final_ok,
        "asked_correctly": asked_correctly,
        "answer_quality": 0.0 if quality is None else quality,
        "judge_comment": comment or "",
        "error": error,
    }


def summarize_hitl(results: list[dict]) -> dict:
    usable = [row for row in results if not row.get("error")]
    stats = confusion([(row["should_clarify"], row["asked"]) for row in usable])
    successes = [bool(row["asked_correctly"] and row["final_ok"]) for row in results]
    qualities = [row["answer_quality"] for row in usable]
    stats["pass_at_1"] = mean_pass_at_1(successes)
    stats["mean_answer_quality"] = sum(qualities) / len(qualities) if qualities else 0.0
    stats["schema_errors"] = sum(1 for row in results if row.get("error"))
    stats["items"] = len(results)
    return stats


def run_hitl_local(model: str = LESSON_MODEL) -> dict:
    results = [run_hitl_row({"input": item["input"], "expected_output": item["expected_output"]}, model) for item in read_dataset("hitl-lesson")]
    summary = summarize_hitl(results)
    summary["model"] = model
    summary["results"] = results
    return summary


def run_sentiment_local(model: str = LESSON_MODEL) -> dict:
    from agent import SchemaError, classify_sentiment

    pairs = []
    errors = 0
    for text, gold in SENTIMENT_ROWS:
        try:
            predicted = classify_sentiment(text, model)
        except SchemaError:
            errors += 1
            continue
        pairs.append((gold, predicted))
    stats = confusion(pairs)
    successes = [gold is predicted for gold, predicted in pairs]
    stats["pass_at_1"] = mean_pass_at_1(successes)
    stats["schema_errors"] = errors
    stats["model"] = model
    return stats


def models_from_payload(payload) -> list[str]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            payload = {}
    if not isinstance(payload, dict):
        payload = {}
    chosen = payload.get("model") or "all"
    if chosen == "all":
        return list(GIGACHAT_MODELS)
    return [chosen]


def run_remote(dataset_name: str, models: list[str]) -> None:
    from langfuse import Evaluation, get_client

    langfuse = get_client()
    dataset = langfuse.get_dataset(dataset_name)
    for model in models:
        if dataset_name == "sentiment-lesson":
            _run_sentiment_experiment(dataset, model, Evaluation)
        else:
            _run_hitl_experiment(dataset, model, Evaluation)
    langfuse.flush()


def _run_hitl_experiment(dataset, model: str, evaluation_cls) -> None:
    def task(*, item, **kwargs):
        return run_hitl_row(
            {"input": item.input, "expected_output": item.expected_output},
            model,
            publish_score=False,
        )

    def asked_evaluator(*, output, **kwargs):
        data = output if isinstance(output, dict) else {}
        comment = data.get("error") or ""
        return evaluation_cls(
            name="asked_correctly",
            value=1.0 if data.get("asked_correctly") else 0.0,
            comment=comment,
        )

    def final_evaluator(*, output, **kwargs):
        data = output if isinstance(output, dict) else {}
        return evaluation_cls(
            name="final_ok",
            value=1.0 if data.get("final_ok") else 0.0,
        )

    def quality_evaluator(*, output, **kwargs):
        data = output if isinstance(output, dict) else {}
        return evaluation_cls(
            name="answer_quality",
            value=float(data.get("answer_quality") or 0.0),
            comment=data.get("judge_comment") or "",
        )

    def aggregate(*, item_results, **kwargs):
        rows = []
        for result in item_results:
            output = result.output if isinstance(result.output, dict) else {}
            rows.append(output)
        summary = summarize_hitl(rows)
        return [
            evaluation_cls(name="precision", value=summary["precision"], comment=f"tp={summary['tp']} fp={summary['fp']}"),
            evaluation_cls(name="recall", value=summary["recall"], comment=f"tp={summary['tp']} fn={summary['fn']}"),
            evaluation_cls(name="f1", value=summary["f1"]),
            evaluation_cls(name="pass_at_1", value=summary["pass_at_1"], comment="n=1, k=1, успех = верная пауза и все фразы"),
            evaluation_cls(name="mean_answer_quality", value=summary["mean_answer_quality"], comment=f"судья {LESSON_MODEL}"),
            evaluation_cls(name="schema_errors", value=summary["schema_errors"]),
        ]

    safe = model.replace("/", "-")
    dataset.run_experiment(
        name=f"hitl {safe}",
        description=f"Полный граф с паузой. Модель агента {model}. Судья {LESSON_MODEL}.",
        task=task,
        evaluators=[asked_evaluator, final_evaluator, quality_evaluator],
        run_evaluators=[aggregate],
        max_concurrency=1,
        metadata={"model": model, "judge_model": LESSON_MODEL},
    )


def _run_sentiment_experiment(dataset, model: str, evaluation_cls) -> None:
    from agent import classify_sentiment

    def task(*, item, **kwargs):
        source = _jsonish(item.input)
        text = source["user_input"] if isinstance(source, dict) else str(source)
        gold = _as_bool(item.expected_output)
        try:
            predicted = classify_sentiment(text, model)
            error = None
        except Exception as exc:
            predicted = None
            error = str(exc)
        return {"predicted": predicted, "gold": gold, "error": error, "text": text}

    def correct_evaluator(*, output, **kwargs):
        data = output if isinstance(output, dict) else {}
        ok = data.get("predicted") is data.get("gold") and not data.get("error")
        return evaluation_cls(name="correct", value=1.0 if ok else 0.0, comment=data.get("error") or "")

    def aggregate(*, item_results, **kwargs):
        pairs = []
        errors = 0
        for result in item_results:
            data = result.output if isinstance(result.output, dict) else {}
            if data.get("error") or data.get("predicted") is None:
                errors += 1
                continue
            pairs.append((bool(data["gold"]), bool(data["predicted"])))
        summary = confusion(pairs)
        successes = [gold is predicted for gold, predicted in pairs]
        return [
            evaluation_cls(name="precision", value=summary["precision"]),
            evaluation_cls(name="recall", value=summary["recall"]),
            evaluation_cls(name="f1", value=summary["f1"]),
            evaluation_cls(name="accuracy", value=summary["accuracy"]),
            evaluation_cls(name="pass_at_1", value=mean_pass_at_1(successes)),
            evaluation_cls(name="schema_errors", value=errors),
        ]

    safe = model.replace("/", "-")
    dataset.run_experiment(
        name=f"sentiment {safe}",
        description=f"Тональность из урока. Модель {model}.",
        task=task,
        evaluators=[correct_evaluator],
        run_evaluators=[aggregate],
        max_concurrency=1,
        metadata={"model": model},
    )


def run_from_webhook(body: dict) -> None:
    dataset_name = body.get("datasetName") or body.get("dataset_name")
    if not dataset_name:
        raise RuntimeError("В вебхуке нет datasetName")
    models = models_from_payload(body.get("payload"))
    run_remote(dataset_name, models)


def print_local() -> None:
    for model in GIGACHAT_MODELS:
        hitl = run_hitl_local(model)
        sentiment = run_sentiment_local(model)
        print(
            f"{model}: hitl F1={hitl['f1']:.2f} pass@1={hitl['pass_at_1']:.2f} "
            f"answer_quality={hitl['mean_answer_quality']:.2f}; "
            f"sentiment F1={sentiment['f1']:.2f}"
        )


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    import settings

    if settings.use_stub() or not settings.langfuse_configured():
        print_local()
    else:
        for name in ("hitl-lesson", "sentiment-lesson"):
            run_remote(name, list(GIGACHAT_MODELS))
            print(f"experiment runs отправлены: {name}")
