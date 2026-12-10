"""MediPlan-V2 tracing with private payloads by default."""

import os
from asyncio import sleep
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values
from langsmith import Client, NotFoundError, trace, tracing_context
from langsmith.utils import LangSmithNotFoundError
from .model import AGENT_CONFIG_KEYS, AGENT_LIMIT_KEYS
from .workspace import ROOT


PROJECT = "MediPlan-V2"
CONFIG_KEYS = {"APIYI_BASE_URL", "APIYI_API_KEY", "APIYI_MODEL", "LANGSMITH_API_KEY", "LANGSMITH_ENDPOINT",
               "LANGSMITH_WORKSPACE_ID", "LANGSMITH_TRACING", "MEDIPLAN_STUDIO_DB", *AGENT_CONFIG_KEYS, *AGENT_LIMIT_KEYS}


def settings(path=None):
    candidates = (ROOT.parent / ".env", ROOT / ".env") if path is None else (path,)
    values = {}
    for candidate in candidates:
        if candidate.is_file():
            values.update({key: value for key, value in dotenv_values(candidate, encoding="utf-8-sig", interpolate=False).items()
                           if key in CONFIG_KEYS and value is not None})
        elif path is not None:
            raise ValueError(f"Environment file not found: {path}")
    return values | {key: os.environ[key] for key in CONFIG_KEYS if key in os.environ}


def protected_output(output):
    usage = output.get("usage_metadata")
    return {"usage_metadata": usage} if usage else {}


def register(client):
    try:
        return client.read_project(project_name=PROJECT)
    except LangSmithNotFoundError:
        return client.create_project(project_name=PROJECT, upsert=True,
                                     description="MediPlan V2 Lead, specialist and engineering tool execution")


async def trace_url(client, project_id, run_id):
    for attempt in range(7):
        try:
            run = await client.runs.retrieve(run_id, project_id=project_id,
                                             selects=["ID", "TRACE_ID", "START_TIME"])
            break
        except NotFoundError:
            if attempt == 6:
                raise
            await sleep(1)
    link = await client.runs.get_url(run.id, project_id=project_id, trace_id=run.trace_id,
                                    start_time=run.start_time)
    return link.url


@contextmanager
def observe(config, task_id, *, enabled=False, synthetic=False, metadata=None):
    if not enabled:
        with tracing_context(enabled=False):
            yield None
        return
    key = config.get("LANGSMITH_API_KEY")
    if not key:
        raise ValueError("Set LANGSMITH_API_KEY in the V2 .env or process environment before tracing")
    client = Client(api_key=key, api_url=config.get("LANGSMITH_ENDPOINT"),
                    workspace_id=config.get("LANGSMITH_WORKSPACE_ID"), timeout_ms=15_000,
                    hide_inputs=not synthetic, hide_outputs=False if synthetic else protected_output)
    project = register(client)
    run_id = uuid4()
    tag = "synthetic-acceptance" if synthetic else "private-payload"
    try:
        with tracing_context(enabled=True, client=client, project_name=PROJECT,
                             tags=["mediplan-v2", tag], metadata=metadata):
            with trace("MediPlan V2", client=client, run_id=run_id,
                       metadata={"thread_id": task_id, "task_id": task_id, "agent": "lead", "trace_mode": tag}):
                yield client, str(project.id), run_id
    finally:
        client.flush()
