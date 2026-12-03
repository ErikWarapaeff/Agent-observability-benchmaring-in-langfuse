import json
import os
import uuid
from dataclasses import dataclass, field

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from typing_extensions import TypedDict

import settings
from catalog import STUB_SENTIMENT
from lesson_prompts import render, sentiment_system
from settings import BASE_URL, LESSON_MODEL


class HITLFormat(BaseModel):
    need_clarification: bool
    query_to_user: str


class DiscriminatorFormat(BaseModel):
    issues: list[str]
    suggestions: list[str]


class ChainOfThoughtsFormat(BaseModel):
    reasoning: list[str]
    answer: str


class IntentFormat(BaseModel):
    is_positive: bool


class AgentState(TypedDict, total=False):
    user_input: str
    reflector_cycles: int
    need_clarification: bool
    query_to_user: str
    reasoning_trace: str
    draft: str
    suggestions: str
    final_answer: str


class SchemaError(RuntimeError):
    pass


def _section(text: str, label: str) -> str:
    if label not in text:
        return text
    tail = text.split(label, 1)[1]
    for other in (
        "Черновой варинт ответа:",
        "Предложения по улучшению:",
        "Запрос от пользователя:",
    ):
        if other == label:
            continue
        if other in tail:
            tail = tail.split(other, 1)[0]
    return tail.strip()


def _stub(dialog: list[dict], structure):
    text = dialog[-1]["content"] if dialog else ""
    if structure is HITLFormat:
        query = _section(text, "Запрос от пользователя:")
        ask = not ("Гигасик" in query and "зло" in query)
        return {
            "need_clarification": ask,
            "query_to_user": "Уточните героя и сюжет." if ask else "",
        }
    if structure is ChainOfThoughtsFormat:
        return {
            "reasoning": ["Черновик повторяет запрос."],
            "answer": _section(text, "Запрос от пользователя:"),
        }
    if structure is DiscriminatorFormat:
        return {"issues": [], "suggestions": []}
    if structure is IntentFormat:
        return {"is_positive": STUB_SENTIMENT.get(text, False)}
    draft = _section(text, "Черновой варинт ответа:")
    return draft or text


def llm_call(dialog, structure=None, model=None, prompt_name=None, prompt_client=None):
    chosen = model or LESSON_MODEL
    if settings.use_stub():
        return _stub(dialog, structure)

    from langfuse.openai import OpenAI

    from lesson_prompts import _langfuse_prompt

    key = os.environ.get("GIGACHAT_KEY")
    if not key:
        raise RuntimeError("Нет GIGACHAT_KEY. Для локальной проверки без модели задайте USE_STUB=1.")

    request_params = {
        "model": chosen,
        "messages": dialog,
        "temperature": 0.0,
        "max_tokens": 1024,
    }
    if prompt_client is None and prompt_name:
        prompt_client = _langfuse_prompt(prompt_name)
    if prompt_client is not None:
        request_params["langfuse_prompt"] = prompt_client

    if structure is not None:
        schema = structure.model_json_schema()
        request_params["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": "llm_answer",
                    "description": "Используй эту функцию для формирования ответа пользователю",
                    "parameters": {
                        "type": schema["type"],
                        "properties": schema["properties"],
                        "required": schema.get("required", []),
                    },
                },
            }
        ]
        request_params["tool_choice"] = {
            "type": "function",
            "function": {"name": "llm_answer"},
        }

    client = OpenAI(api_key=key, base_url=BASE_URL)
    response = client.chat.completions.create(**request_params)
    choice = response.choices[0]
    if structure is None:
        return choice.message.content or ""

    tool_calls = choice.message.tool_calls or []
    answer_call = next(
        (call for call in tool_calls if call.function.name == "llm_answer"),
        None,
    )
    if answer_call is None:
        raise SchemaError(
            "Вызов модели со структурой не вернул tool_calls. "
            f"model={chosen}; finish_reason={choice.finish_reason!r}; "
            f"content={choice.message.content!r}"
        )
    return json.loads(answer_call.function.arguments)


def _model_from_config(config) -> str:
    configurable = {}
    if config is not None:
        if isinstance(config, dict):
            configurable = config.get("configurable") or {}
        else:
            configurable = getattr(config, "get", lambda key, default=None: default)(
                "configurable", {}
            ) or {}
    return configurable.get("model") or LESSON_MODEL


def hitl_need_func(state, config):
    current_prompt, prompt_client = render("hitl-need", user_query=state["user_input"])
    response = llm_call(
        [{"role": "user", "content": current_prompt}],
        structure=HITLFormat,
        model=_model_from_config(config),
        prompt_name="hitl-need",
        prompt_client=prompt_client,
    )
    return {
        "need_clarification": response["need_clarification"],
        "query_to_user": response["query_to_user"],
    }


def hitl_feedback_func(state):
    human_feedback = interrupt(state["query_to_user"])
    return {"user_input": state["user_input"] + "\n" + human_feedback}


def cot_node_func(state, config):
    current_prompt, prompt_client = render("cot", user_query=state["user_input"])
    response = llm_call(
        [{"role": "user", "content": current_prompt}],
        structure=ChainOfThoughtsFormat,
        model=_model_from_config(config),
        prompt_name="cot",
        prompt_client=prompt_client,
    )
    reasoning = response["reasoning"]
    if isinstance(reasoning, list):
        reasoning = "\n".join(str(item) for item in reasoning)
    return {"reasoning_trace": reasoning, "draft": response["answer"]}


def discriminator_node_func(state, config):
    current_prompt, prompt_client = render(
        "discriminator",
        user_query=state["user_input"],
        draft=state["draft"],
    )
    response = llm_call(
        [{"role": "user", "content": current_prompt}],
        structure=DiscriminatorFormat,
        model=_model_from_config(config),
        prompt_name="discriminator",
        prompt_client=prompt_client,
    )
    suggestions = response.get("suggestions") or []
    suggestions_repr = "\n\n".join(
        f"Предложение {index}:\n{doc}" for index, doc in enumerate(suggestions)
    )
    return {"suggestions": suggestions_repr}


def generator_node_func(state, config):
    current_prompt, prompt_client = render(
        "generator",
        user_query=state["user_input"],
        draft=state["draft"],
        suggestions=state.get("suggestions") or "",
    )
    response = llm_call(
        [{"role": "user", "content": current_prompt}],
        model=_model_from_config(config),
        prompt_name="generator",
        prompt_client=prompt_client,
    )
    return {
        "final_answer": response,
        "draft": response,
        "reflector_cycles": state["reflector_cycles"] - 1,
    }


def classify_sentiment(text: str, model: str | None = None) -> bool:
    system = sentiment_system()
    response = llm_call(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        structure=IntentFormat,
        model=model or LESSON_MODEL,
        prompt_name="sentiment",
    )
    return bool(response["is_positive"])


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("hitl_need_node", hitl_need_func)
    graph.add_node("hitl_feedback_node", hitl_feedback_func)
    graph.add_node("cot_node", cot_node_func)
    graph.add_node("discriminator_node", discriminator_node_func)
    graph.add_node("generator_node", generator_node_func)
    graph.add_edge(START, "hitl_need_node")
    graph.add_conditional_edges(
        "hitl_need_node",
        lambda state: "hitl_feedback_node" if state["need_clarification"] else "cot_node",
        {"hitl_feedback_node": "hitl_feedback_node", "cot_node": "cot_node"},
    )
    graph.add_edge("hitl_feedback_node", "cot_node")
    graph.add_edge("cot_node", "discriminator_node")
    graph.add_edge("discriminator_node", "generator_node")
    graph.add_conditional_edges(
        "generator_node",
        lambda state: "discriminator_node" if state["reflector_cycles"] > 0 else "END",
        {"discriminator_node": "discriminator_node", "END": END},
    )
    return graph.compile(checkpointer=InMemorySaver())


graph = build_graph()

THREADS: dict[str, dict] = {}


@dataclass
class Turn:
    thread_id: str
    events: list = field(default_factory=list)
    interrupted: bool = False
    question: str | None = None
    final_answer: str | None = None
    answer_quality: float | None = None
    judge_comment: str | None = None
    error: str | None = None


def _public_event(event: dict) -> dict:
    if "__interrupt__" not in event:
        return event
    payload = event["__interrupt__"]
    value = payload[0].value if payload else ""
    return {"__interrupt__": value}


def _config(thread_id: str, model: str, with_callbacks: bool = True) -> dict:
    from tracing import callbacks_for_graph

    config = {"configurable": {"thread_id": thread_id, "model": model}}
    if with_callbacks:
        config["callbacks"] = callbacks_for_graph()
    return config


def _state_values(thread_id: str, model: str) -> dict:
    try:
        return graph.get_state(_config(thread_id, model, with_callbacks=False)).values or {}
    except Exception:
        return {}


def _finish(turn: Turn, span, user_input: str, human_answer: str | None, publish_score: bool) -> Turn:
    if turn.error or turn.interrupted or not turn.final_answer:
        if span is not None:
            span.update(output={"question": turn.question, "error": turn.error})
        return turn
    from judge import judge_answer
    from tracing import record_answer_quality

    score, comment = judge_answer(user_input, human_answer, turn.final_answer)
    turn.answer_quality = score
    turn.judge_comment = comment
    if span is not None:
        span.update(
            input={
                "user_input": user_input,
                "human_answer": human_answer or "Уточнения не было.",
            },
            output={"final_answer": turn.final_answer},
        )
    if publish_score:
        record_answer_quality(span, score, comment)
    return turn


def start_turn(
    user_input: str,
    thread_id: str | None = None,
    model: str | None = None,
    reflector_cycles: int = 1,
    publish_score: bool = True,
) -> Turn:
    from tracing import hitl_trace

    thread_id = thread_id or str(uuid.uuid4())
    chosen = model or LESSON_MODEL
    THREADS[thread_id] = {
        "model": chosen,
        "user_input": user_input,
        "human_answer": None,
        "asked": False,
    }
    turn = Turn(thread_id=thread_id)
    payload = {"user_input": user_input, "model": chosen, "reflector_cycles": reflector_cycles}
    with hitl_trace(thread_id, chosen, payload) as span:
        try:
            for event in graph.stream(
                {"user_input": user_input, "reflector_cycles": reflector_cycles},
                _config(thread_id, chosen),
                stream_mode="updates",
            ):
                public = _public_event(event)
                turn.events.append(public)
                if "__interrupt__" in public:
                    turn.interrupted = True
                    turn.question = public["__interrupt__"]
                    THREADS[thread_id]["asked"] = True
                    THREADS[thread_id]["question"] = turn.question
        except SchemaError as exc:
            turn.error = str(exc)
        except Exception as exc:
            turn.error = str(exc)
        turn.final_answer = _state_values(thread_id, chosen).get("final_answer")
        return _finish(turn, span, user_input, None, publish_score)


def resume_turn(thread_id: str, answer: str, publish_score: bool = True) -> Turn:
    from tracing import hitl_trace

    saved = THREADS.get(thread_id) or {}
    chosen = saved.get("model") or LESSON_MODEL
    user_input = saved.get("user_input") or ""
    saved["human_answer"] = answer
    THREADS[thread_id] = saved
    turn = Turn(thread_id=thread_id)
    with hitl_trace(
        thread_id,
        chosen,
        {"user_input": user_input, "human_answer": answer, "model": chosen},
    ) as span:
        try:
            for event in graph.stream(
                Command(resume=answer),
                _config(thread_id, chosen),
                stream_mode="updates",
            ):
                public = _public_event(event)
                turn.events.append(public)
                if "__interrupt__" in public:
                    turn.interrupted = True
                    turn.question = public["__interrupt__"]
        except SchemaError as exc:
            turn.error = str(exc)
        except Exception as exc:
            turn.error = str(exc)
        turn.final_answer = _state_values(thread_id, chosen).get("final_answer")
        return _finish(turn, span, user_input, answer, publish_score)
