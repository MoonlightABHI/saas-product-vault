from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

from .models import ProjectRecord


def project_to_dict(project: ProjectRecord) -> dict[str, object]:
    return {
        "id": project.id,
        "name": project.name,
        "path": project.path,
        "favorite": project.favorite,
        "status": project.status,
        "stage": project.stage,
        "brief": project.brief,
        "tags": project.tags,
        "notes": project.notes,
        "product_url": project.product_url,
        "github_url": project.github_url,
        "deployment_url": project.deployment_url,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "last_seen_at": project.last_seen_at,
        "last_opened_at": project.last_opened_at,
        "missing": project.missing,
        "tech_stack": project.tech_stack,
        "readme_path": project.readme_path,
        "last_modified_at": project.last_modified_at,
        "folder_size_bytes": project.folder_size_bytes,
        "file_count": project.file_count,
        "git_branch": project.git_branch,
        "git_dirty": project.git_dirty,
        "vault_initialized": project.vault_initialized,
        "vault_initialized_at": project.vault_initialized_at,
        "prototype_path": project.prototype_path,
        "documentation_path": project.documentation_path,
        "branding_path": project.branding_path,
        "ui_assets_path": project.ui_assets_path,
        "product_brief_path": project.product_brief_path,
        "roadmap_path": project.roadmap_path,
        "logo_path": project.logo_path,
        "color_palette_path": project.color_palette_path,
        "brand_brief_path": project.brand_brief_path,
        "asset_summary": project.asset_summary,
    }


def export_json(projects: Iterable[ProjectRecord], output_path: str | Path) -> Path:
    path = Path(output_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [project_to_dict(project) for project in projects]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def export_csv(projects: Iterable[ProjectRecord], output_path: str | Path) -> Path:
    path = Path(output_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [project_to_dict(project) for project in projects]
    fieldnames = [
        "id",
        "name",
        "path",
        "favorite",
        "status",
        "stage",
        "brief",
        "tags",
        "notes",
        "product_url",
        "github_url",
        "deployment_url",
        "created_at",
        "updated_at",
        "last_seen_at",
        "last_opened_at",
        "missing",
        "tech_stack",
        "readme_path",
        "last_modified_at",
        "folder_size_bytes",
        "file_count",
        "git_branch",
        "git_dirty",
        "vault_initialized",
        "vault_initialized_at",
        "prototype_path",
        "documentation_path",
        "branding_path",
        "ui_assets_path",
        "product_brief_path",
        "roadmap_path",
        "logo_path",
        "color_palette_path",
        "brand_brief_path",
        "asset_summary",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            row = dict(row)
            row["tags"] = ", ".join(row.get("tags") or [])
            row["tech_stack"] = ", ".join(row.get("tech_stack") or [])
            row["asset_summary"] = json.dumps(row.get("asset_summary") or {}, ensure_ascii=False)
            writer.writerow(row)
    return path
