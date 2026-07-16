from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from .models import DetectedProject, ProjectRecord, clean_url, normalize_path, split_tags, utc_now

DEFAULT_STATUSES = ["Active", "Planning", "Building", "Blocked", "Testing", "Ready", "Launched", "Paused", "Completed", "Archived"]
PRODUCT_STAGES = ["Idea", "Research", "Prompt Ready", "Prototype", "MVP", "Working Product", "Testing", "Ready for Launch", "Launched", "Paused", "Archived"]


def default_data_dir(app_name: str = "SaaSProjectIndexer") -> Path:
    import os
    import platform

    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / app_name


class SQLiteStore:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else default_data_dir() / "projects.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def _migrate(self) -> None:
        with self._lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL UNIQUE,
                    favorite INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Active',
                    tags TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    last_opened_at TEXT,
                    missing INTEGER NOT NULL DEFAULT 0,
                    tech_stack TEXT NOT NULL DEFAULT '[]',
                    readme_path TEXT,
                    last_modified_at TEXT,
                    folder_size_bytes INTEGER NOT NULL DEFAULT 0,
                    file_count INTEGER NOT NULL DEFAULT 0,
                    git_branch TEXT,
                    git_dirty INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_projects_name ON projects(name);
                CREATE INDEX IF NOT EXISTS idx_projects_status ON projects(status);
                CREATE INDEX IF NOT EXISTS idx_projects_favorite ON projects(favorite);
                CREATE INDEX IF NOT EXISTS idx_projects_last_opened ON projects(last_opened_at);
                """
            )
            self._add_missing_columns(
                "projects",
                {
                    "brief": "TEXT NOT NULL DEFAULT ''",
                    "stage": "TEXT NOT NULL DEFAULT 'Idea'",
                    "product_url": "TEXT NOT NULL DEFAULT ''",
                    "github_url": "TEXT NOT NULL DEFAULT ''",
                    "deployment_url": "TEXT NOT NULL DEFAULT ''",
                    "prototype_path": "TEXT",
                    "documentation_path": "TEXT",
                    "branding_path": "TEXT",
                    "ui_assets_path": "TEXT",
                    "product_brief_path": "TEXT",
                    "roadmap_path": "TEXT",
                    "logo_path": "TEXT",
                    "color_palette_path": "TEXT",
                    "brand_brief_path": "TEXT",
                    "asset_summary": "TEXT NOT NULL DEFAULT '{}'",
                    "vault_initialized": "INTEGER NOT NULL DEFAULT 0",
                    "vault_initialized_at": "TEXT",
                    "vault_prompted": "INTEGER NOT NULL DEFAULT 0",
                },
            )
            self.conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_projects_stage ON projects(stage);
                CREATE INDEX IF NOT EXISTS idx_projects_vault ON projects(vault_initialized);
                """
            )
            self.conn.commit()

    def _add_missing_columns(self, table: str, columns: dict[str, str]) -> None:
        existing = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for column, ddl in columns.items():
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self.conn.commit()

    def get_root_folder(self) -> str | None:
        return self.get_setting("root_folder")

    def set_root_folder(self, path: str | Path) -> None:
        self.set_setting("root_folder", normalize_path(path))

    def get_scan_depth(self) -> int:
        raw = self.get_setting("scan_depth", "1")
        try:
            return max(1, min(5, int(raw or "1")))
        except ValueError:
            return 1

    def set_scan_depth(self, depth: int) -> None:
        self.set_setting("scan_depth", str(max(1, min(5, depth))))

    def get_poll_interval(self) -> float:
        raw = self.get_setting("poll_interval_seconds", "2.0")
        try:
            return max(0.5, min(60.0, float(raw or "2.0")))
        except ValueError:
            return 2.0

    def set_poll_interval(self, seconds: float) -> None:
        self.set_setting("poll_interval_seconds", str(max(0.5, min(60.0, seconds))))

    def get_auto_profile_sync(self) -> bool:
        raw = self.get_setting("auto_profile_sync", "1")
        return raw != "0"

    def set_auto_profile_sync(self, enabled: bool) -> None:
        self.set_setting("auto_profile_sync", "1" if enabled else "0")

    def list_projects(self, include_missing: bool = True) -> list[ProjectRecord]:
        with self._lock:
            if include_missing:
                rows = self.conn.execute("SELECT * FROM projects ORDER BY favorite DESC, name COLLATE NOCASE ASC").fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM projects WHERE missing = 0 ORDER BY favorite DESC, name COLLATE NOCASE ASC"
                ).fetchall()
            return [self._row_to_project(row) for row in rows]

    def list_projects_needing_vault(self, limit: int = 20, *, unprompted_only: bool = False) -> list[ProjectRecord]:
        with self._lock:
            extra = "AND vault_prompted = 0" if unprompted_only else ""
            rows = self.conn.execute(
                f"""
                SELECT * FROM projects
                WHERE missing = 0 AND vault_initialized = 0 {extra}
                ORDER BY created_at DESC, name COLLATE NOCASE ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [self._row_to_project(row) for row in rows]

    def get_project(self, project_id: int) -> ProjectRecord | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return self._row_to_project(row) if row else None

    def get_project_by_path(self, path: str | Path) -> ProjectRecord | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM projects WHERE path = ?", (normalize_path(path),)).fetchone()
            return self._row_to_project(row) if row else None

    def upsert_detected_projects(self, detected: Iterable[DetectedProject], root_folder: str | Path | None = None) -> tuple[int, int, int]:
        """Insert/update detected projects and mark missing ones.

        Returns (new_count, updated_count, missing_count).
        """
        now = utc_now()
        detected_list = list(detected)
        seen_paths = {item.path for item in detected_list}
        new_count = 0
        updated_count = 0

        with self._lock:
            with self.conn:
                for item in detected_list:
                    existing = self.conn.execute("SELECT id, vault_initialized FROM projects WHERE path = ?", (item.path,)).fetchone()
                    if existing:
                        self.conn.execute(
                            """
                            UPDATE projects SET
                                name = ?,
                                updated_at = ?,
                                last_seen_at = ?,
                                missing = 0,
                                tech_stack = ?,
                                readme_path = ?,
                                last_modified_at = ?,
                                folder_size_bytes = ?,
                                file_count = ?,
                                git_branch = ?,
                                git_dirty = ?,
                                status = CASE WHEN status = 'Active' AND ? != '' THEN ? ELSE status END,
                                prototype_path = COALESCE(?, prototype_path),
                                documentation_path = COALESCE(?, documentation_path),
                                branding_path = COALESCE(?, branding_path),
                                ui_assets_path = COALESCE(?, ui_assets_path),
                                product_brief_path = COALESCE(?, product_brief_path),
                                roadmap_path = COALESCE(?, roadmap_path),
                                logo_path = COALESCE(?, logo_path),
                                color_palette_path = COALESCE(?, color_palette_path),
                                brand_brief_path = COALESCE(?, brand_brief_path),
                                asset_summary = ?,
                                vault_initialized = CASE WHEN ? = 1 THEN 1 ELSE vault_initialized END,
                                brief = CASE WHEN brief = '' AND ? != '' THEN ? ELSE brief END,
                                stage = CASE WHEN stage = 'Idea' AND ? != '' THEN ? ELSE stage END,
                                product_url = CASE WHEN product_url = '' AND ? != '' THEN ? ELSE product_url END,
                                github_url = CASE WHEN github_url = '' AND ? != '' THEN ? ELSE github_url END,
                                deployment_url = CASE WHEN deployment_url = '' AND ? != '' THEN ? ELSE deployment_url END
                            WHERE path = ?
                            """,
                            (
                                item.name,
                                now,
                                now,
                                json.dumps(item.tech_stack),
                                item.readme_path,
                                item.last_modified_at,
                                item.folder_size_bytes,
                                item.file_count,
                                item.git_branch,
                                None if item.git_dirty is None else int(item.git_dirty),
                                item.status,
                                item.status,
                                item.prototype_path,
                                item.documentation_path,
                                item.branding_path,
                                item.ui_assets_path,
                                item.product_brief_path,
                                item.roadmap_path,
                                item.logo_path,
                                item.color_palette_path,
                                item.brand_brief_path,
                                json.dumps(item.asset_summary),
                                int(item.vault_initialized),
                                item.brief,
                                item.brief,
                                item.stage,
                                item.stage,
                                item.product_url,
                                item.product_url,
                                item.github_url,
                                item.github_url,
                                item.deployment_url,
                                item.deployment_url,
                                item.path,
                            ),
                        )
                        updated_count += 1
                    else:
                        self.conn.execute(
                            """
                            INSERT INTO projects(
                                name, path, favorite, status, tags, notes, created_at, updated_at,
                                last_seen_at, missing, tech_stack, readme_path, last_modified_at,
                                folder_size_bytes, file_count, git_branch, git_dirty,
                                brief, stage, product_url, github_url, deployment_url,
                                prototype_path, documentation_path, branding_path, ui_assets_path,
                                product_brief_path, roadmap_path, logo_path, color_palette_path, brand_brief_path,
                                asset_summary, vault_initialized, vault_initialized_at, vault_prompted
                            ) VALUES (?, ?, 0, ?, ?, '', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                            """,
                            (
                                item.name,
                                item.path,
                                item.status if item.status in DEFAULT_STATUSES else "Active",
                                json.dumps(split_tags([])),
                                now,
                                now,
                                now,
                                json.dumps(item.tech_stack),
                                item.readme_path,
                                item.last_modified_at,
                                item.folder_size_bytes,
                                item.file_count,
                                item.git_branch,
                                None if item.git_dirty is None else int(item.git_dirty),
                                item.brief,
                                item.stage or "Idea",
                                clean_url(item.product_url),
                                clean_url(item.github_url),
                                clean_url(item.deployment_url),
                                item.prototype_path,
                                item.documentation_path,
                                item.branding_path,
                                item.ui_assets_path,
                                item.product_brief_path,
                                item.roadmap_path,
                                item.logo_path,
                                item.color_palette_path,
                                item.brand_brief_path,
                                json.dumps(item.asset_summary),
                                int(item.vault_initialized),
                                now if item.vault_initialized else None,
                            ),
                        )
                        new_count += 1

                missing_count = 0
                if root_folder is not None:
                    root_path = normalize_path(root_folder)
                    rows = self.conn.execute("SELECT path FROM projects WHERE missing = 0").fetchall()
                    for row in rows:
                        path = row["path"]
                        try:
                            inside_root = Path(path).is_relative_to(root_path)  # type: ignore[arg-type]
                        except TypeError:
                            inside_root = str(path).startswith(str(root_path))
                        if inside_root and path not in seen_paths:
                            self.conn.execute(
                                "UPDATE projects SET missing = 1, updated_at = ? WHERE path = ?",
                                (now, path),
                            )
                            missing_count += 1
        return new_count, updated_count, missing_count

    def update_project_user_fields(
        self,
        project_id: int,
        *,
        favorite: bool | None = None,
        status: str | None = None,
        tags: list[str] | str | None = None,
        notes: str | None = None,
        brief: str | None = None,
        stage: str | None = None,
        product_url: str | None = None,
        github_url: str | None = None,
        deployment_url: str | None = None,
        prototype_path: str | None = None,
    ) -> None:
        with self._lock:
            project = self.get_project(project_id)
            if not project:
                return
            values: dict[str, Any] = {"updated_at": utc_now()}
            if favorite is not None:
                values["favorite"] = int(favorite)
            if status is not None:
                values["status"] = status.strip() or "Active"
            if tags is not None:
                values["tags"] = json.dumps(split_tags(tags))
            if notes is not None:
                values["notes"] = notes
            if brief is not None:
                values["brief"] = brief
            if stage is not None:
                values["stage"] = stage.strip() or "Idea"
            if product_url is not None:
                values["product_url"] = clean_url(product_url)
            if github_url is not None:
                values["github_url"] = clean_url(github_url)
            if deployment_url is not None:
                values["deployment_url"] = clean_url(deployment_url)
            if prototype_path is not None:
                values["prototype_path"] = prototype_path.strip() or None
            assignments = ", ".join(f"{key} = ?" for key in values)
            params = list(values.values()) + [project_id]
            self.conn.execute(f"UPDATE projects SET {assignments} WHERE id = ?", params)
            self.conn.commit()

    def update_project_asset_fields(
        self,
        project_id: int,
        *,
        prototype_path: str | None = None,
        documentation_path: str | None = None,
        branding_path: str | None = None,
        ui_assets_path: str | None = None,
        product_brief_path: str | None = None,
        roadmap_path: str | None = None,
        logo_path: str | None = None,
        color_palette_path: str | None = None,
        brand_brief_path: str | None = None,
        asset_summary: dict[str, int] | None = None,
        vault_initialized: bool | None = None,
    ) -> None:
        values: dict[str, Any] = {"updated_at": utc_now()}
        for key, value in {
            "prototype_path": prototype_path,
            "documentation_path": documentation_path,
            "branding_path": branding_path,
            "ui_assets_path": ui_assets_path,
            "product_brief_path": product_brief_path,
            "roadmap_path": roadmap_path,
            "logo_path": logo_path,
            "color_palette_path": color_palette_path,
            "brand_brief_path": brand_brief_path,
        }.items():
            if value is not None:
                values[key] = value
        if asset_summary is not None:
            values["asset_summary"] = json.dumps(asset_summary)
        if vault_initialized is not None:
            values["vault_initialized"] = int(vault_initialized)
            if vault_initialized:
                values["vault_initialized_at"] = utc_now()
                values["vault_prompted"] = 1
        with self._lock:
            assignments = ", ".join(f"{key} = ?" for key in values)
            params = list(values.values()) + [project_id]
            self.conn.execute(f"UPDATE projects SET {assignments} WHERE id = ?", params)
            self.conn.commit()

    def mark_vault_prompted(self, project_ids: Iterable[int]) -> None:
        ids = [int(pid) for pid in project_ids]
        if not ids:
            return
        with self._lock:
            self.conn.executemany(
                "UPDATE projects SET vault_prompted = 1, updated_at = ? WHERE id = ?",
                [(utc_now(), pid) for pid in ids],
            )
            self.conn.commit()

    def mark_opened(self, project_id: int) -> None:
        now = utc_now()
        with self._lock:
            self.conn.execute("UPDATE projects SET last_opened_at = ?, updated_at = ? WHERE id = ?", (now, now, project_id))
            self.conn.commit()

    def delete_project_reference(self, project_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            self.conn.commit()

    def search_projects(self, query: str, include_missing: bool = True) -> list[ProjectRecord]:
        query = query.strip().casefold()
        projects = self.list_projects(include_missing=include_missing)
        if not query:
            return projects
        words = [word for word in query.split() if word]
        result: list[ProjectRecord] = []
        for project in projects:
            haystack = " ".join(
                [
                    project.name,
                    project.path,
                    project.status,
                    project.stage,
                    project.brief,
                    project.notes,
                    project.product_url,
                    project.github_url,
                    project.deployment_url,
                    project.display_asset_summary,
                    " ".join(project.tags),
                    " ".join(project.tech_stack),
                    project.git_branch or "",
                ]
            ).casefold()
            if all(word in haystack for word in words):
                result.append(project)
        return result

    def _row_to_project(self, row: sqlite3.Row) -> ProjectRecord:
        def loads_list(value: str | None) -> list[str]:
            if not value:
                return []
            try:
                raw = json.loads(value)
            except Exception:
                return []
            return [str(item) for item in raw if str(item).strip()]

        def loads_dict(value: str | None) -> dict[str, int]:
            if not value:
                return {}
            try:
                raw = json.loads(value)
            except Exception:
                return {}
            if not isinstance(raw, dict):
                return {}
            result: dict[str, int] = {}
            for key, val in raw.items():
                try:
                    result[str(key)] = int(val)
                except Exception:
                    continue
            return result

        return ProjectRecord(
            id=row["id"],
            name=row["name"],
            path=row["path"],
            favorite=bool(row["favorite"]),
            status=row["status"],
            tags=loads_list(row["tags"]),
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_seen_at=row["last_seen_at"],
            last_opened_at=row["last_opened_at"],
            missing=bool(row["missing"]),
            tech_stack=loads_list(row["tech_stack"]),
            readme_path=row["readme_path"],
            last_modified_at=row["last_modified_at"],
            folder_size_bytes=int(row["folder_size_bytes"] or 0),
            file_count=int(row["file_count"] or 0),
            git_branch=row["git_branch"],
            git_dirty=None if row["git_dirty"] is None else bool(row["git_dirty"]),
            brief=row["brief"],
            stage=row["stage"],
            product_url=row["product_url"],
            github_url=row["github_url"],
            deployment_url=row["deployment_url"],
            prototype_path=row["prototype_path"],
            documentation_path=row["documentation_path"],
            branding_path=row["branding_path"],
            ui_assets_path=row["ui_assets_path"],
            product_brief_path=row["product_brief_path"],
            roadmap_path=row["roadmap_path"],
            logo_path=row["logo_path"],
            color_palette_path=row["color_palette_path"],
            brand_brief_path=row["brand_brief_path"],
            asset_summary=loads_dict(row["asset_summary"]),
            vault_initialized=bool(row["vault_initialized"]),
            vault_initialized_at=row["vault_initialized_at"],
            vault_prompted=bool(row["vault_prompted"]),
        )
