import json

from pydantic import BaseModel

import settings
from lesson_prompts import read_prompt
from settings import LESSON_MODEL


class JudgeFormat(BaseModel):
    score: float
    comment: str


def judge_input(user_input: str, human_answer: str | None) -> str:
    if human_answer:
        human_line = human_answer
    else:
        human_line = "Уточнения не было."
    return f"Запрос пользователя:\n{user_input}\n\nРеплика человека:\n{human_line}"


def snap_score(value: float) -> float:
    if value >= 0.75:
        return 1.0
    if value >= 0.25:
        return 0.5
    return 0.0


def build_judge_prompt(model_input: str, output: str) -> str:
    template = read_prompt("answer-quality")
    return (
        template.replace("{{input}}", model_input).replace("{{output}}", output)
    )


def judge_answer(user_input: str, human_answer: str | None, final_answer: str) -> tuple[float, str]:
    model_input = judge_input(user_input, human_answer)
    prompt = build_judge_prompt(model_input, final_answer)
    if settings.use_stub():
        if not final_answer.strip():
            return 0.0, "заглушка: пустой ответ"
        return 1.0, "заглушка"

    from agent import llm_call

    parsed = llm_call(
        [{"role": "user", "content": prompt}],
        structure=JudgeFormat,
        model=LESSON_MODEL,
        prompt_name="answer-quality",
    )
    score = snap_score(float(parsed["score"]))
    comment = str(parsed.get("comment") or "")
    return score, comment


def judge_payload(user_input: str, human_answer: str | None, final_answer: str) -> dict:
    score, comment = judge_answer(user_input, human_answer, final_answer)
    return {"answer_quality": score, "judge_comment": comment, "judge_input": judge_input(user_input, human_answer)}


def dumps_done(final_answer: str, score: float, comment: str) -> str:
    return json.dumps(
        {
            "done": True,
            "final_answer": final_answer,
            "answer_quality": score,
            "judge_comment": comment,
        },
        ensure_ascii=False,
    )
