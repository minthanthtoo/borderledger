from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from .db import Database


def log(
    db: Database,
    actor_id: str | int,
    action: str,
    entity_type: str,
    entity_id: str | int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    db.conn.execute(
        """
        INSERT INTO audit_log
            (actor_id, action, entity_type, entity_id, before_json, after_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(actor_id),
            action,
            entity_type,
            str(entity_id),
            json.dumps(before, sort_keys=True) if before is not None else None,
            json.dumps(after, sort_keys=True) if after is not None else None,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    db.conn.commit()


def recent(db: Database, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.conn.execute(
        """
        SELECT id, actor_id, action, entity_type, entity_id, created_at
        FROM audit_log
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
