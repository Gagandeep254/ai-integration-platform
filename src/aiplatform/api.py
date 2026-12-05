"""One REST API for every tool and workflow.

    GET    /tools                 the tools and workflows, with their request schemas
    POST   /tools/{key}/run       run and wait for the result
    POST   /jobs/{key}            queue a job, returns at once (202)
    GET    /jobs                  history (?tool=blog&limit=20)
    GET    /jobs/{id}             progress, then the summary and the full result
    DELETE /jobs/{id}             remove from the history
    GET    /stats                 job counts by state
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, ValidationError

from aiplatform import __version__
from aiplatform.models import Job, JobState
from aiplatform.runner import Platform, UnknownTool

app = FastAPI(
    title="AI Integration Platform",
    version=__version__,
    description="Four AI tools (blog posts, LinkedIn posts, emails, Streamlit apps) and the "
                "workflows that connect them, behind one API with a job queue and history.",
)


@lru_cache
def get_platform() -> Platform:
    return Platform()


PlatformDep = Annotated[Platform, Depends(get_platform)]


class ToolInfo(BaseModel):
    key: str
    name: str
    icon: str
    description: str
    kind: str
    minutes: str
    request_schema: dict[str, Any]


class JobItem(BaseModel):
    id: str
    tool: str
    title: str
    state: JobState
    created: float
    seconds: float | None
    score: int | None
    ready: bool | None
    error: str


def _item(job: Job) -> JobItem:
    return JobItem(id=job.id, tool=job.tool, title=job.title, state=job.state,
                   created=job.created, seconds=job.seconds,
                   score=job.summary.score if job.summary else None,
                   ready=job.summary.ready if job.summary else None, error=job.error)


def _checked(platform: Platform, key: str, payload: dict[str, Any]) -> None:
    try:
        platform.validate(key, payload)
    except UnknownTool:
        raise HTTPException(404, f"unknown tool '{key}'; see GET /tools") from None
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False)) \
            from None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/tools", response_model=list[ToolInfo])
def tools(platform: PlatformDep) -> list[ToolInfo]:
    return [ToolInfo(key=t.key, name=t.name, icon=t.icon, description=t.description,
                     kind=t.kind, minutes=t.minutes,
                     request_schema=t.request_model.model_json_schema())
            for t in platform.tools.values()]


@app.post("/tools/{key}/run", response_model=Job)
def run(key: str, platform: PlatformDep,
        payload: Annotated[dict[str, Any], Body()]) -> Job:
    _checked(platform, key, payload)
    return platform.run_now(key, payload)


@app.post("/jobs/{key}", response_model=Job, status_code=202)
def submit(key: str, platform: PlatformDep,
           payload: Annotated[dict[str, Any], Body()]) -> Job:
    _checked(platform, key, payload)
    return platform.submit(key, payload)


@app.get("/jobs", response_model=list[JobItem])
def history(platform: PlatformDep, tool: str | None = None,
            limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[JobItem]:
    return [_item(j) for j in platform.history(tool=tool, limit=limit)]


@app.get("/jobs/{job_id}", response_model=Job)
def job(job_id: str, platform: PlatformDep) -> Job:
    found = platform.get(job_id)
    if found is None:
        raise HTTPException(404, "job not found")
    return found


@app.delete("/jobs/{job_id}", status_code=204)
def delete(job_id: str, platform: PlatformDep) -> None:
    if not platform.store.delete(job_id):
        raise HTTPException(404, "job not found")


@app.get("/stats")
def stats(platform: PlatformDep) -> dict[str, int]:
    return platform.store.stats()


def main() -> None:
    import uvicorn

    uvicorn.run("aiplatform.api:app", host="0.0.0.0", port=8000)
