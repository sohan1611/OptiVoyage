"""Bounded background jobs with durable progress, cooperative cancellation and SSE."""

import logging
from _thread import LockType
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
from threading import BoundedSemaphore, Condition, Lock
from uuid import uuid4

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from optivoyage_api.db.jobs import INTERRUPTED, JobStore, as_job
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.analytics import Job, JobEvent, JobKind, JobStatus
from optivoyage_api.schemas.models import JobAccepted, Problem
from optivoyage_api.security.identity import current
from optivoyage_api.services import audit

logger = logging.getLogger(__name__)
TERMINAL = {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELED, JobStatus.EXPIRED}
type Progress = Callable[[float, str], None]
type Commit = Callable[[], tuple[str, str]]
type Work = Callable[[Progress], Commit]
type DurableCommit = Callable[[Session], tuple[str, str]]
type DurableWork = Callable[[Progress], DurableCommit]
type _Commit = Callable[[Session | None], tuple[str, str]]
type _Work = Callable[[Progress], _Commit]


@dataclass(slots=True)
class _Record:
    job: Job
    tenant: str
    fingerprint: str | None = None
    events: list[JobEvent] = field(default_factory=list)
    lock: LockType = field(default_factory=Lock)


def request_fingerprint(payload: object) -> str:
    """Hash a normalized JSON payload without storing its raw inputs."""
    return sha256(dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _event(job: Job) -> JobEvent:
    return JobEvent(
        job_id=job.job_id,
        status=job.status,
        progress=job.progress,
        message=job.message,
        error=job.error,
        at=job.finished_at or datetime.now(UTC),
    )


class JobManager:
    """Run a bounded queue and retain recent snapshots in memory for status and event reads."""

    def __init__(
        self,
        workers: int = 2,
        ttl_seconds: float = 3600,
        queue_capacity: int = 32,
        max_active_per_tenant: int | None = None,
        *,
        engine: Engine | None = None,
    ) -> None:
        self._store = JobStore(engine) if engine is not None else None
        if self._store is not None:
            self._store.interrupt_active()
        self._per_tenant = max_active_per_tenant
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="planning")
        self._slots = BoundedSemaphore(workers + queue_capacity)
        self._condition = Condition()
        self._submissions = Lock()
        self._records: dict[str, _Record] = {}
        self._ttl = timedelta(seconds=ttl_seconds)
        self._closed = False
        self._totals = {"succeeded": 0, "failed": 0, "canceled": 0}

    def _expire(self) -> None:
        cutoff = datetime.now(UTC) - self._ttl
        for key, record in list(self._records.items()):
            finished = record.job.finished_at
            if finished is None or finished >= cutoff:
                continue
            if self._store is not None or finished + self._ttl < cutoff:
                del self._records[key]
            elif record.job.status is not JobStatus.EXPIRED:
                record.job = record.job.model_copy(
                    update={
                        "status": JobStatus.EXPIRED,
                        "message": "Job status retention expired",
                        "result_type": None,
                        "result_id": None,
                        "error": None,
                    }
                )

    def _lookup(self, job_id: str) -> _Record:
        tenant = current().tenant
        with self._condition:
            self._expire()
            record = self._records.get(job_id)
            if record is not None and record.tenant == tenant:
                return record
        if self._store is not None and (job := self._store.get(tenant, job_id)) is not None:
            return _Record(job, tenant)
        raise ProblemError(404, "Not Found", f"Unknown job: {job_id}")

    def submit(self, kind: JobKind, work: Work) -> JobAccepted:
        """Queue unkeyed computation with a callback that needs no database session."""

        def run(progress: Progress) -> _Commit:
            commit = work(progress)
            return lambda _: commit()

        return self._submit(kind, run, None, None)[0]

    def submit_request(
        self, kind: JobKind, work: DurableWork, request: object, key: str | None
    ) -> tuple[JobAccepted, bool]:
        """Queue computation and persist its result in the same transaction as its success."""
        if self._store is None:
            raise RuntimeError("Durable jobs require a database")

        def run(progress: Progress) -> _Commit:
            commit = work(progress)

            def persist(session: Session | None) -> tuple[str, str]:
                assert session is not None
                return commit(session)

            return persist

        return self._submit(kind, run, request_fingerprint(request), key)

    def _submit(
        self, kind: JobKind, work: _Work, fingerprint: str | None, key: str | None
    ) -> tuple[JobAccepted, bool]:
        tenant = current().tenant
        transaction = audit.transaction(self._store.engine) if self._store else nullcontext()
        with self._submissions:
            reserved = False
            try:
                with transaction as session:
                    previous = (
                        JobStore.keyed(session, tenant, kind, key) if session and key else None
                    )
                    if previous is not None:
                        if previous.request_fingerprint != fingerprint:
                            raise ProblemError(
                                409,
                                "Conflict",
                                "Idempotency-Key already used with a different request",
                            )
                        if (
                            error := as_job(previous).error
                        ) is None or error.type != INTERRUPTED.type:
                            return self._accepted(previous.id), True
                    with self._condition:
                        self._expire()
                        active = [
                            record
                            for record in self._records.values()
                            if record.tenant == tenant and record.job.status not in TERMINAL
                        ]
                        equivalent = next(
                            (
                                r
                                for r in active
                                if fingerprint is not None
                                and r.fingerprint == fingerprint
                                and r.job.kind == kind
                            ),
                            None,
                        )
                        if equivalent is None:
                            self._reserve_slot(len(active))
                            reserved = True
                    if equivalent is not None:
                        if session is not None and previous is not None:
                            JobStore.rebind(session, previous.id, equivalent.job.job_id)
                        elif session is not None and key is not None:
                            JobStore.bind(session, tenant, kind, key, equivalent.job.job_id)
                        return self._accepted(equivalent.job.job_id), True
                    job = Job(
                        job_id=str(uuid4()),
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
                    )
                    if session is not None:
                        JobStore.create(
                            session,
                            job,
                            tenant,
                            fingerprint,
                            key,
                            previous.id if previous is not None else None,
                        )
                record = _Record(job, tenant, fingerprint)
                with self._condition:
                    self._records[job.job_id] = record
                # Results inherit the tenant and actor from the submitting request.
                try:
                    self._executor.submit(copy_context().run, self._run, record, work)
                except RuntimeError:
                    self._stop(record, interrupted=self._store is not None)
                    raise
            except Exception:
                if reserved:
                    self._slots.release()
                raise
        return self._accepted(job.job_id), False

    def _reserve_slot(self, active: int) -> None:
        if self._per_tenant is not None and active >= self._per_tenant:
            raise ProblemError(
                429,
                "Too Many Requests",
                f"Your organization already has {active} computations running; wait for one to finish.",
            )
        if self._closed or not self._slots.acquire(blocking=False):
            raise ProblemError(503, "Service Unavailable", "Job queue is full or shutting down")

    @staticmethod
    def _accepted(job_id: str) -> JobAccepted:
        return JobAccepted(
            job_id=job_id,
            status_url=f"/api/v1/jobs/{job_id}",
            events_url=f"/api/v1/jobs/{job_id}/events",
        )

    def _publish(self, record: _Record, job: Job) -> None:
        with self._condition:
            if job.status.value in self._totals and record.job.status not in TERMINAL:
                self._totals[job.status.value] += 1
            record.job = job
            record.events.append(_event(job))
            self._condition.notify_all()

    def _write(self, record: _Record, **changes: object) -> None:
        job = record.job.model_copy(update=changes)
        if self._store is not None:
            with Session(self._store.engine) as session, session.begin():
                if not self._store.write(session, job):
                    raise CancelledError()
        self._publish(record, job)

    def _finish(self, record: _Record, commit: _Commit) -> None:
        job = record.job.model_copy(
            update={
                "status": JobStatus.SUCCEEDED,
                "progress": 1,
                "message": "Completed",
                "finished_at": datetime.now(UTC),
            }
        )
        if self._store is None:
            job.result_type, job.result_id = commit(None)
        else:
            with audit.transaction(self._store.engine) as session:
                # Claim the active record. The claim and all result rows roll back together.
                if not self._store.write(session, job):
                    raise CancelledError()
                job.result_type, job.result_id = commit(session)
                self._store.write(session, job, active_only=False)
        self._publish(record, job)

    def _refresh(self, record: _Record) -> None:
        if self._store is not None:
            saved = self._store.get(record.tenant, record.job.job_id)
            if saved is not None:
                self._publish(record, saved)

    def _run(self, record: _Record, work: _Work) -> None:
        def progress(value: float, message: str) -> None:
            with record.lock:
                if record.job.status in TERMINAL:
                    raise CancelledError()
                self._write(
                    record,
                    progress=max(record.job.progress, min(1, max(0, value))),
                    message=message,
                )

        try:
            with record.lock:
                if record.job.status in TERMINAL:
                    return
                self._write(record, status=JobStatus.RUNNING, started_at=datetime.now(UTC))
            commit = work(progress)
            # Cancellation and result commit serialize per job, independent of other status reads.
            with record.lock:
                if record.job.status not in TERMINAL:
                    self._finish(record, commit)
        except CancelledError:
            with record.lock:
                if record.job.status not in TERMINAL:
                    self._stop(record)
        except Exception as exc:
            logger.exception("Job failed job_id=%s kind=%s", record.job.job_id, record.job.kind)
            with record.lock:
                if record.job.status not in TERMINAL:
                    try:
                        self._write(
                            record,
                            status=JobStatus.FAILED,
                            message="Failed",
                            finished_at=datetime.now(UTC),
                            error=Problem(
                                type="about:blank",
                                title="Job failed",
                                status=500,
                                detail=exc.detail
                                if isinstance(exc, ProblemError)
                                else "Computation failed",
                            ),
                        )
                    except CancelledError:
                        self._refresh(record)
        finally:
            self._slots.release()

    def _stop(self, record: _Record, *, interrupted: bool = False) -> None:
        try:
            self._write(
                record,
                status=JobStatus.FAILED if interrupted else JobStatus.CANCELED,
                message=INTERRUPTED.title if interrupted else "Canceled",
                error=INTERRUPTED if interrupted else None,
                finished_at=datetime.now(UTC),
            )
        except CancelledError:
            self._refresh(record)

    def stats(self) -> dict[str, int]:
        """Active jobs and terminal totals since start, for readiness and monitoring."""
        with self._condition:
            active = sum(r.job.status not in TERMINAL for r in self._records.values())
            return {"active": active, **self._totals}

    def get(self, job_id: str) -> Job:
        """Return a detached current status snapshot or an unknown-job problem."""
        return self._lookup(job_id).job.model_copy(deep=True)

    def cancel(self, job_id: str) -> None:
        """Cancel queued/running work; discard compute results at the next phase boundary."""
        record = self._lookup(job_id)
        with record.lock:
            if record.job.status in TERMINAL:
                raise ProblemError(409, "Conflict", "Job already finished")
            self._stop(record)
            if record.job.status != JobStatus.CANCELED:
                raise ProblemError(409, "Conflict", "Job already finished")

    def events(self, job_id: str) -> Iterator[str]:
        """Replay the current state then emit updates, with a 15-second idle heartbeat."""
        record = self._lookup(job_id)
        with self._condition:
            cursor = len(record.events)
            first = _event(record.job)

        def stream() -> Iterator[str]:
            nonlocal cursor
            event = first
            while True:
                name = event.status.value if event.status in TERMINAL else "progress"
                payload = event.model_dump_json(exclude={"error"} if event.error is None else None)
                yield f"event: {name}\ndata: {payload}\n\n"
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
        """Stop unfinished attempts and drain workers before disposing their database."""
        with self._submissions, self._condition:
            self._closed = True
            records = list(self._records.values())
        for record in records:
            with record.lock:
                if record.job.status not in TERMINAL:
                    self._stop(record, interrupted=self._store is not None)
        self._executor.shutdown(wait=True, cancel_futures=True)
