"""Append-only, hash-chained audit trail.

Every audited write runs inside ``transaction``: a process lock (and, on PostgreSQL, a
transaction-scoped advisory lock) is taken *before* any row is written, so entries chain in
commit order without lock inversions against the database write lock. Database triggers
reject UPDATE and DELETE on ``audit_log`` (migration 0004).
"""

import hashlib
import json
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from optivoyage_api.db.models import AuditLog
from optivoyage_api.security.identity import Principal, current

_chain = threading.RLock()
ADVISORY_KEY = 724_001


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """Open one write transaction that may append audit entries."""
    with _chain, Session(engine) as session, session.begin():
        if engine.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_KEY})
        yield session


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def entry_hash(entry: AuditLog) -> str:
    """SHA-256 over the previous hash and this entry's canonical content."""
    content = {
        "prev": entry.prev_hash,
        "at": _utc(entry.at).isoformat(),
        "action": entry.action,
        "entity": entry.entity,
        "entity_id": entry.entity_id,
        "tenant": entry.tenant_id,
        "actor": entry.actor,
        "role": entry.role,
        "payload": entry.payload,
    }
    encoded = json.dumps(content, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def record(
    session: Session,
    action: str,
    entity: str,
    entity_id: str,
    payload: dict[str, object],
    at: datetime | None = None,
    *,
    principal: Principal | None = None,
) -> AuditLog:
    """Append one entry attributed to a principal; call inside ``transaction``."""
    principal = principal or current()
    previous = session.scalar(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1))
    entry = AuditLog(
        at=_utc(at or datetime.now(UTC)),
        action=action,
        entity=entity,
        entity_id=entity_id,
        payload=payload,
        tenant_id=principal.tenant,
        actor=principal.user,
        role=principal.role,
        prev_hash=previous,
    )
    entry.hash = entry_hash(entry)
    session.add(entry)
    session.flush()
    return entry


def verify(entries: Sequence[AuditLog]) -> tuple[bool, int]:
    """Check the whole chain in id order; entries written before hashing count as legacy."""
    previous: str | None = None
    legacy = 0
    for entry in entries:
        if entry.hash is None:
            legacy += 1
            previous = None
            continue
        if entry.prev_hash != previous or entry_hash(entry) != entry.hash:
            return False, legacy
        previous = entry.hash
    return True, legacy


def chain(session: Session) -> list[AuditLog]:
    return list(session.scalars(select(AuditLog).order_by(AuditLog.id)))
