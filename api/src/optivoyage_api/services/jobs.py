"""Bounded in-process jobs with phase progress, cooperative cancellation and SSE."""

import logging
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
from threading import BoundedSemaphore, Condition
from uuid import uuid4

from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.analytics import Job, JobEvent, JobKind, JobStatus
from optivoyage_api.schemas.models import JobAccepted, Problem
from optivoyage_api.security.identity import current

logger = logging.getLogger(__name__)
TERMINAL = {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELED, JobStatus.EXPIRED}
type Progress = Callable[[float, str], None]
type Commit = Callable[[], tuple[str, str]]
type Work = Callable[[Progress], Commit]


@dataclass(slots=True)
class _Record:
    job: Job
    events: list[JobEvent] = field(default_factory=list)
    fingerprint: str | None = None
    tenant: str = "demo"


def request_fingerprint(payload: object) -> str:
    """Hash a normalized JSON payload without storing its raw inputs."""
    return sha256(dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class JobManager:
    """Run at most workers tasks with a bounded queue; retain terminal records for TTL seconds."""

    def __init__(
        self,
        workers: int = 2,
        ttl_seconds: float = 3600,
        queue_capacity: int = 32,
        max_active_per_tenant: int | None = None,
    ) -> None:
        self._per_tenant = max_active_per_tenant
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="planning")
        self._slots = BoundedSemaphore(workers + queue_capacity)
        self._condition = Condition()
        self._records: dict[str, _Record] = {}
        self._keys: dict[tuple[str, JobKind, str], str] = {}
        self._ttl = timedelta(seconds=ttl_seconds)
        self._closed = False
        self._totals = {"succeeded": 0, "failed": 0, "canceled": 0}

    def _expire(self) -> None:
        cutoff = datetime.now(UTC) - self._ttl
        for key, record in list(self._records.items()):
            finished = record.job.finished_at
            if finished is None or finished >= cutoff:
                continue
            if finished + self._ttl < cutoff:
                del self._records[key]
            elif record.job.status is not JobStatus.EXPIRED:
                record.job.status = JobStatus.EXPIRED
                record.job.message = "Job status retention expired"
                record.job.result_type = record.job.result_id = None
                record.job.error = None
        self._keys = {key: job_id for key, job_id in self._keys.items() if job_id in self._records}

    def _lookup(self, job_id: str) -> _Record:
        self._expire()
        record = self._records.get(job_id)
        # Another tenant's job is indistinguishable from an unknown one.
        if record is None or record.tenant != current().tenant:
            raise ProblemError(404, "Not Found", f"Unknown job: {job_id}")
        return record

    def submit(self, kind: JobKind, work: Work) -> JobAccepted:
        """Queue real compute work and its deferred atomic persistence callback."""
        return self._submit(kind, work, None, None)[0]

    def submit_request(
        self, kind: JobKind, work: Work, request: object, key: str | None
    ) -> tuple[JobAccepted, bool]:
        """Atomically reuse an equivalent active job or replay an explicit key."""
        return self._submit(kind, work, request_fingerprint(request), key)

    def _submit(
        self, kind: JobKind, work: Work, fingerprint: str | None, key: str | None
    ) -> tuple[JobAccepted, bool]:
        with self._condition:
            self._expire()
            tenant = current().tenant
            key_scope = (tenant, kind, key) if key is not None else None
            previous = self._keys.get(key_scope) if key_scope is not None else None
            if previous is not None:
                if self._records[previous].fingerprint != fingerprint:
                    raise ProblemError(
                        409, "Conflict", "Idempotency-Key already used with a different request"
                    )
                return self._accepted(previous), True
            if fingerprint is not None:
                for job_id, record in self._records.items():
                    if (
                        record.tenant == tenant
                        and record.job.kind == kind
                        and record.fingerprint == fingerprint
                        and record.job.status not in TERMINAL
                    ):
                        if key_scope is not None:
                            self._keys[key_scope] = job_id
                        return self._accepted(job_id), True
            active = sum(
                r.tenant == tenant and r.job.status not in TERMINAL for r in self._records.values()
            )
            if self._per_tenant is not None and active >= self._per_tenant:
                raise ProblemError(
                    429,
                    "Too Many Requests",
                    f"Your organization already has {active} computations running; "
                    "wait for one to finish.",
                )
            if self._closed or not self._slots.acquire(blocking=False):
                raise ProblemError(503, "Service Unavailable", "Job queue is full or shutting down")
            job_id = str(uuid4())
            record = _Record(
                Job(
                    job_id=job_id,
                    kind=kind,
                    status=JobStatus.QUEUED,
                    progress=0,
                    message="Queued",
                    created_at=datetime.now(UTC),
                    started_at=None,
                    finished_at=None,
                    result_type=None,
                    result_id=None,
                    error=None,
                ),
                fingerprint=fingerprint,
                tenant=tenant,
            )
            self._records[job_id] = record
            try:
                # The worker inherits the caller's identity, so results are owned correctly.
                self._executor.submit(copy_context().run, self._run, record, work)
            except RuntimeError:
                del self._records[job_id]
                self._slots.release()
                raise
            if key_scope is not None:
                self._keys[key_scope] = job_id
        return self._accepted(job_id), False

    @staticmethod
    def _accepted(job_id: str) -> JobAccepted:
        return JobAccepted(
            job_id=job_id,
            status_url=f"/api/v1/jobs/{job_id}",
            events_url=f"/api/v1/jobs/{job_id}/events",
        )

    def _publish(self, record: _Record) -> None:
        job = record.job
        record.events.append(
            JobEvent(
                job_id=job.job_id,
                status=job.status,
                progress=job.progress,
                message=job.message,
                at=datetime.now(UTC),
            )
        )
        self._condition.notify_all()

    def _run(self, record: _Record, work: Work) -> None:
        def progress(value: float, message: str) -> None:
            with self._condition:
                if record.job.status in TERMINAL:
                    raise CancelledError()
                record.job.progress = max(record.job.progress, min(1, max(0, value)))
                record.job.message = message
                self._publish(record)

        try:
            with self._condition:
                if record.job.status in TERMINAL:
                    return
                record.job.status = JobStatus.RUNNING
                record.job.started_at = datetime.now(UTC)
                self._publish(record)
            commit = work(progress)
            # Cancellation and commit share the lock: a cancelled result can never be persisted.
            with self._condition:
                if record.job.status in TERMINAL:
                    return
                record.job.result_type, record.job.result_id = commit()
                record.job.status = JobStatus.SUCCEEDED
                record.job.progress = 1
                record.job.message = "Completed"
                record.job.finished_at = datetime.now(UTC)
                self._totals["succeeded"] += 1
                self._publish(record)
        except CancelledError:
            with self._condition:
                if record.job.status not in TERMINAL:
                    self._totals["canceled"] += 1
                    record.job.status = JobStatus.CANCELED
                    record.job.message = "Canceled"
                    record.job.finished_at = datetime.now(UTC)
                    self._publish(record)
        except Exception as exc:
            # Stable, alertable line: no request inputs, only the job identity and type.
            logger.exception("Job failed job_id=%s kind=%s", record.job.job_id, record.job.kind)
            with self._condition:
                if record.job.status not in TERMINAL:
                    self._totals["failed"] += 1
                    record.job.status = JobStatus.FAILED
                    record.job.message = "Failed"
                    record.job.finished_at = datetime.now(UTC)
                    record.job.error = Problem(
                        type="about:blank",
                        title="Job failed",
                        status=500,
                        detail=exc.detail
                        if isinstance(exc, ProblemError)
                        else "Computation failed",
                    )
                    self._publish(record)
        finally:
            self._slots.release()

    def stats(self) -> dict[str, int]:
        """Active jobs and terminal totals since start, for readiness and monitoring."""
        with self._condition:
            active = sum(r.job.status not in TERMINAL for r in self._records.values())
            return {"active": active, **self._totals}

    def get(self, job_id: str) -> Job:
        """Return a detached current status snapshot or an unknown-job problem."""
        with self._condition:
            return self._lookup(job_id).job.model_copy(deep=True)

    def cancel(self, job_id: str) -> None:
        """Cancel queued/running work; discard compute results at the next phase boundary."""
        with self._condition:
            record = self._lookup(job_id)
            if record.job.status in TERMINAL:
                raise ProblemError(409, "Conflict", "Job already finished")
            self._totals["canceled"] += 1
            record.job.status = JobStatus.CANCELED
            record.job.message = "Canceled"
            record.job.finished_at = datetime.now(UTC)
            self._publish(record)

    def events(self, job_id: str) -> Iterator[str]:
        """Replay the current state then emit updates, with a 15-second idle heartbeat."""
        with self._condition:
            record = self._lookup(job_id)
            cursor = len(record.events)
            job = record.job
            first = JobEvent(
                job_id=job.job_id,
                status=job.status,
                progress=job.progress,
                message=job.message,
                at=datetime.now(UTC),
            )

        def stream() -> Iterator[str]:
            nonlocal cursor
            event = first
            while True:
                name = event.status.value if event.status in TERMINAL else "progress"
                yield f"event: {name}\ndata: {event.model_dump_json()}\n\n"
                if event.status in TERMINAL:
                    return
                while True:
                    with self._condition:
                        if cursor < len(record.events):
                            event = record.events[cursor]
                            cursor += 1
                            break
                        position = cursor

                        def published(position: int = position) -> bool:
                            return position < len(record.events)

                        ready = self._condition.wait_for(published, timeout=15)
                    if not ready:
                        yield ": heartbeat\n\n"

        return stream()

    def close(self) -> None:
        """Cancel unfinished work and drain workers before disposing their database."""
        with self._condition:
            self._closed = True
            for record in self._records.values():
                if record.job.status not in TERMINAL:
                    record.job.status = JobStatus.CANCELED
                    record.job.message = "Canceled during shutdown"
                    record.job.finished_at = datetime.now(UTC)
                    self._publish(record)
        self._executor.shutdown(wait=True, cancel_futures=True)
