"""In-process job queue for live runs.

A live run takes from under a minute to several minutes, longer than a browser or proxy should hold
one request open, so ``POST /live/analyze`` returns a job id at once and the client polls
``GET /live/jobs/{id}``. Jobs live in memory: run the service as a single replica (Railway
``numReplicas`` 1). A restart drops unfinished jobs; finished analyses are also written to the
analysis store, so ``GET /api/v2/rg/analyses/{id}`` keeps serving them while the container lives.

Settings: ``RG_LIVE_MAX_CONCURRENT`` (default 2) runs at once, the rest wait in the queue;
``RG_LIVE_JOB_TIMEOUT_S`` (default 900) caps one run; finished jobs are kept for
``RG_LIVE_JOB_TTL_S`` (default 7200) seconds.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.rg.schemas import AnalysisResult

log = logging.getLogger("regbridge.rg_live")

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
MAX_JOBS = 500


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class Job:
    job_id: str
    model: str
    pair_id: str
    created_at: str = field(default_factory=_now)
    status: JobStatus = "queued"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    result: AnalysisResult | None = None
    _created_mono: float = field(default_factory=time.monotonic)
    _started_mono: float | None = None
    _finished_mono: float | None = None
    _task: asyncio.Task[None] | None = field(default=None, repr=False)

    def public(self, *, include_result: bool = True) -> dict[str, Any]:
        end = self._finished_mono or time.monotonic()
        payload: dict[str, Any] = {
            "job_id": self.job_id,
            "status": self.status,
            "model": self.model,
            "pair_id": self.pair_id,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": round(end - (self._started_mono or end), 1),
            "queued_seconds": round((self._started_mono or end) - self._created_mono, 1),
            "analysis_id": self.result.analysis_id if self.result else None,
            "error": self.error,
        }
        if include_result:
            payload["result"] = (
                self.result.model_dump(mode="json") if self.result is not None else None
            )
        return payload


class JobQueue:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._semaphore: asyncio.Semaphore | None = None

    def _sem(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(_int_env("RG_LIVE_MAX_CONCURRENT", 2))
        return self._semaphore

    def _prune(self) -> None:
        ttl = _int_env("RG_LIVE_JOB_TTL_S", 7200)
        now = time.monotonic()
        for job_id, job in list(self._jobs.items()):
            if job._finished_mono is not None and now - job._finished_mono > ttl:
                del self._jobs[job_id]
        finished = sorted(
            (job for job in self._jobs.values() if job._finished_mono is not None),
            key=lambda job: job._finished_mono or 0.0,
        )
        while len(self._jobs) > MAX_JOBS and finished:
            del self._jobs[finished.pop(0).job_id]

    def active(self) -> int:
        return sum(job.status in ("queued", "running") for job in self._jobs.values())

    def get(self, job_id: str) -> Job | None:
        self._prune()
        return self._jobs.get(job_id)

    def submit(self, model: str, pair_id: str, run: Callable[[], Awaitable[AnalysisResult]]) -> Job:
        self._prune()
        job = Job(job_id=f"rgjob-{uuid.uuid4().hex[:16]}", model=model, pair_id=pair_id)
        self._jobs[job.job_id] = job
        task = asyncio.get_running_loop().create_task(self._execute(job, run))
        job._task = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job

    def cancel(self, job_id: str) -> Job | None:
        """Stop a queued or running job (its model calls are abandoned); leave a finished one."""
        job = self.get(job_id)
        if job is None:
            return None
        if job.status in ("queued", "running") and job._task is not None:
            job._task.cancel()
            job.status = "cancelled"
            job.error = "The live run was cancelled. No decision was made."
            job.finished_at = _now()
            job._finished_mono = time.monotonic()
            log.info("live job %s cancelled (model %s)", job.job_id, job.model)
        return job

    async def _execute(self, job: Job, run: Callable[[], Awaitable[AnalysisResult]]) -> None:
        try:
            await self._run(job, run)
        except asyncio.CancelledError:
            # cancel() has already recorded the outcome; the task ends here.
            return

    async def _run(self, job: Job, run: Callable[[], Awaitable[AnalysisResult]]) -> None:
        async with self._sem():
            if job.status == "cancelled":
                return
            job.status = "running"
            job.started_at = _now()
            job._started_mono = time.monotonic()
            try:
                timeout = _int_env("RG_LIVE_JOB_TIMEOUT_S", 900)
                job.result = await asyncio.wait_for(run(), timeout=timeout)
                job.status = "completed"
            except TimeoutError:
                job.status = "failed"
                job.error = (
                    "The live run took longer than this deployment allows. Try a shorter document."
                )
                log.warning("live job %s timed out (model %s)", job.job_id, job.model)
            except Exception as error:
                job.status = "failed"
                job.error = (
                    "The live run failed before it produced an analysis (model provider or "
                    "pipeline error). No decision was made. Please try again or choose "
                    "another model."
                )
                # Identifiers only; provider messages can echo document text.
                log.warning(
                    "live job %s failed (model %s): %s", job.job_id, job.model, type(error).__name__
                )
            finally:
                if job.finished_at is None:
                    job.finished_at = _now()
                    job._finished_mono = time.monotonic()


QUEUE = JobQueue()
