"""The platform: the tool registry, the job queue and the history in one object.

Jobs run one at a time in a background thread. A local model can only work on one
request at a time anyway, and queueing keeps the web app and the API responsive while a
ten-minute workflow is running. Progress messages are saved as they arrive.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from aiplatform.models import Job, ProgressLine
from aiplatform.store import JobStore
from aiplatform.tools import Tool, default_tools
from aiplatform.workflows import add_workflows

log = logging.getLogger(__name__)
MAX_PROGRESS_LINES = 200


class UnknownTool(KeyError):
    pass


class Platform:
    def __init__(self, tools: dict[str, Tool] | None = None,
                 store: JobStore | None = None, workers: int = 1) -> None:
        self.tools = add_workflows(tools if tools is not None else default_tools())
        self.store = store if store is not None else JobStore(
            os.environ.get("AIPLATFORM_DB", "data/history.db"))
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="job")
        self._futures: dict[str, Future] = {}
        self._lock = threading.Lock()

    def tool(self, key: str) -> Tool:
        if key not in self.tools:
            raise UnknownTool(key)
        return self.tools[key]

    def validate(self, key: str, payload: dict[str, Any]) -> Any:
        """The tool's own request model; raises pydantic.ValidationError when it is invalid."""
        return self.tool(key).request_model.model_validate(payload)

    # -- running -------------------------------------------------------------------

    def run_now(self, key: str, payload: dict[str, Any]) -> Job:
        """Run in the calling thread and return the finished job (it is saved too)."""
        job = self._new_job(key, payload)
        self._execute(job.id)
        return self.store.get(job.id)  # type: ignore[return-value]

    def submit(self, key: str, payload: dict[str, Any]) -> Job:
        """Queue a job and return at once; poll get() for progress and the result."""
        job = self._new_job(key, payload)
        with self._lock:
            self._futures[job.id] = self._pool.submit(self._execute, job.id)
        return job

    def wait(self, job_id: str, timeout: float | None = None) -> Job | None:
        future = self._futures.get(job_id)
        if future is not None:
            future.result(timeout=timeout)
        return self.store.get(job_id)

    def get(self, job_id: str) -> Job | None:
        return self.store.get(job_id)

    def history(self, tool: str | None = None, limit: int = 50) -> list[Job]:
        return self.store.list(tool=tool, limit=limit)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # -- internals -----------------------------------------------------------------

    def _new_job(self, key: str, payload: dict[str, Any]) -> Job:
        tool = self.tool(key)
        request = self.validate(key, payload)
        job = Job(id=uuid.uuid4().hex[:12], tool=key, title=tool.title_of(request)[:200],
                  created=time.time(), request=request.model_dump(mode="json"))
        self.store.save(job)
        return job

    def _execute(self, job_id: str) -> None:
        job = self.store.get(job_id)
        if job is None:
            return
        tool = self.tools[job.tool]
        job.state, job.started = "running", time.time()
        self.store.save(job)

        def progress(message: str) -> None:
            job.progress.append(ProgressLine(at=time.time(), message=str(message)[:300]))
            del job.progress[:-MAX_PROGRESS_LINES]
            self.store.save(job)

        try:
            request = tool.request_model.model_validate(job.request)
            result = tool.run(request, progress)
            job.summary = tool.summarize(result)
            job.result = result.model_dump(mode="json")
            job.state = "done"
        except Exception as exc:  # the job fails, the platform does not
            log.exception("job %s (%s) failed", job.id, job.tool)
            job.state, job.error = "failed", f"{type(exc).__name__}: {exc}"[:1000]
        job.finished = time.time()
        self.store.save(job)
