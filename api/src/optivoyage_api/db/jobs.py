"""Portable persistence for job status, result references and replay keys."""

from datetime import UTC, datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from optivoyage_api.db.models import JobKey, JobRecord
from optivoyage_api.schemas.analytics import Job, JobKind, JobStatus
from optivoyage_api.schemas.models import Problem

ACTIVE = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
INTERRUPTED = Problem(
    type="/problems/job-interrupted",
    title="Job interrupted",
    status=503,
    detail="The server restarted before this job finished. Submit it again.",
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def as_job(row: JobRecord) -> Job:
    """Detach a database row as the public job snapshot."""
    return Job(
        job_id=row.id,
        kind=JobKind(row.kind),
        status=JobStatus(row.status),
        progress=row.progress,
        message=row.message,
        created_at=_utc(row.created_at),
        started_at=_utc(row.started_at) if row.started_at is not None else None,
        finished_at=_utc(row.finished_at) if row.finished_at is not None else None,
        result_type=row.result_type,
        result_id=row.result_id,
        error=Problem.model_validate(row.problem) if row.problem is not None else None,
    )


def _state(job: Job) -> dict[str, object]:
    return {
        "status": job.status.value,
        "progress": job.progress,
        "message": job.message,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "result_type": job.result_type,
        "result_id": job.result_id,
        "problem": job.error.model_dump(mode="json") if job.error is not None else None,
        "updated_at": datetime.now(UTC),
    }


class JobStore:
    """Read tenant jobs and write status while an attempt is still active."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def interrupt_active(self) -> None:
        """End attempts whose worker did not finish before startup."""
        now = datetime.now(UTC)
        with Session(self.engine) as session, session.begin():
            session.execute(
                update(JobRecord)
                .where(JobRecord.status.in_(ACTIVE))
                .values(
                    status=JobStatus.FAILED.value,
                    message=INTERRUPTED.title,
                    problem=INTERRUPTED.model_dump(mode="json"),
                    finished_at=now,
                    updated_at=now,
                )
            )

    def get(self, tenant: str, job_id: str) -> Job | None:
        """Read an attempt belonging to this tenant."""
        with Session(self.engine) as session:
            row = session.scalar(
                select(JobRecord).where(JobRecord.id == job_id, JobRecord.tenant_id == tenant)
            )
            return as_job(row) if row is not None else None

    @staticmethod
    def keyed(session: Session, tenant: str, kind: JobKind, key: str) -> JobRecord | None:
        """Find the attempt currently bound to a tenant's key."""
        return session.scalar(
            select(JobRecord)
            .join(JobKey, JobKey.job_id == JobRecord.id)
            .where(JobKey.tenant_id == tenant, JobKey.kind == kind.value, JobKey.key == key)
        )

    @staticmethod
    def create(
        session: Session,
        job: Job,
        tenant: str,
        fingerprint: str | None,
        key: str | None,
        interrupted_id: str | None,
    ) -> None:
        """Persist a queued attempt and bind or rebind its explicit keys."""
        session.add(
            JobRecord(
                id=job.job_id,
                kind=job.kind.value,
                tenant_id=tenant,
                request_fingerprint=fingerprint,
                idempotency_key=key,
                created_at=job.created_at,
                **_state(job),
            )
        )
        session.flush()
        if interrupted_id is not None:
            JobStore.rebind(session, interrupted_id, job.job_id)
        elif key is not None:
            JobStore.bind(session, tenant, job.kind, key, job.job_id)

    @staticmethod
    def rebind(session: Session, interrupted_id: str, job_id: str) -> None:
        """Move every alias from an interrupted attempt to its replacement."""
        session.execute(update(JobKey).where(JobKey.job_id == interrupted_id).values(job_id=job_id))

    @staticmethod
    def bind(session: Session, tenant: str, kind: JobKind, key: str, job_id: str) -> None:
        """Remember another explicit key for an equivalent active attempt."""
        session.add(JobKey(tenant_id=tenant, kind=kind.value, key=key, job_id=job_id))

    @staticmethod
    def write(session: Session, job: Job, *, active_only: bool = True) -> bool:
        """Write a snapshot, refusing to overwrite an already terminated attempt by default."""
        query = update(JobRecord).where(JobRecord.id == job.job_id)
        if active_only:
            query = query.where(JobRecord.status.in_(ACTIVE))
        return (
            session.execute(
                query.values(**_state(job)).returning(JobRecord.id)
            ).scalar_one_or_none()
            is not None
        )
