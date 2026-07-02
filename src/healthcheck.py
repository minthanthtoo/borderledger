from __future__ import annotations

from .config import backup_dir, backup_max_age_hours, db_file, load_dotenv, remote_backup_dir
from .data_ops import latest_backup_age_hours
from .db import Database
from .integrity import format_integrity_issues, validate_database


def main() -> None:
    load_dotenv()
    db = Database(db_file())
    try:
        issues = validate_database(db)
        if issues:
            print(format_integrity_issues(issues))
            raise SystemExit(1)
        max_age = backup_max_age_hours()
        if max_age > 0:
            local_age = latest_backup_age_hours(backup_dir())
            if local_age is None or local_age > max_age:
                print(f"backup stale: local age={local_age} max_hours={max_age}")
                raise SystemExit(1)
            remote_dir = remote_backup_dir()
            if remote_dir is not None:
                remote_age = latest_backup_age_hours(remote_dir)
                if remote_age is None or remote_age > max_age:
                    print(f"backup stale: remote age={remote_age} max_hours={max_age}")
                    raise SystemExit(1)
        row = db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
        version = row["value"] if row else "unknown"
        print(f"ok schema_version={version}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
