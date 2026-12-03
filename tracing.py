from contextlib import contextmanager

import settings


def callbacks_for_graph() -> list:
    if not settings.langfuse_configured():
        return []
    from langfuse.langchain import CallbackHandler

    return [CallbackHandler()]


@contextmanager
def hitl_trace(thread_id: str, model: str, payload: dict):
    if not settings.langfuse_configured():
        yield None
        return

    from langfuse import get_client, propagate_attributes

    langfuse = get_client()
    with langfuse.start_as_current_observation(as_type="agent", name="hitl-service") as span:
        span.update(input=payload)
        try:
            with propagate_attributes(
                session_id=thread_id,
                tags=["hitl-service"],
                metadata={"model": model},
            ):
                yield span
        finally:
            langfuse.flush()


def record_answer_quality(span, score: float, comment: str) -> None:
    if span is None or not settings.langfuse_configured():
        return
    from langfuse import get_client

    langfuse = get_client()
    trace_id = langfuse.get_current_trace_id()
    if not trace_id:
        return
    observation_id = getattr(span, "id", None)
    langfuse.create_score(
        trace_id=trace_id,
        observation_id=observation_id,
        name="answer_quality",
        value=score,
        data_type="NUMERIC",
        comment=comment,
    )
    langfuse.flush()
