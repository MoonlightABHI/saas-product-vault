from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

ISO_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(ISO_FMT)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        if value.endswith("Z"):
            return datetime.strptime(value, ISO_FMT).replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def normalize_path(path: str | Path) -> str:
    """Return a stable absolute path string for database keys."""
    return str(Path(path).expanduser().resolve())


def split_tags(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = value.replace(";", ",").split(",")
    else:
        raw = list(value)
    seen: set[str] = set()
    tags: list[str] = []
    for item in raw:
        tag = str(item).strip()
        key = tag.lower()
        if tag and key not in seen:
            tags.append(tag)
            seen.add(key)
    return tags


def clean_url(value: str | None) -> str:
    return (value or "").strip()


@dataclass(slots=True)
class ProjectRecord:
    id: int | None = None
    name: str = ""
    path: str = ""
    favorite: bool = False
    status: str = "Active"
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    last_seen_at: str = field(default_factory=utc_now)
    last_opened_at: str | None = None
    missing: bool = False
    tech_stack: list[str] = field(default_factory=list)
    readme_path: str | None = None
    last_modified_at: str | None = None
    folder_size_bytes: int = 0
    file_count: int = 0
    git_branch: str | None = None
    git_dirty: bool | None = None

    # V2 Product Vault profile fields.
    brief: str = ""
    stage: str = "Idea"
    product_url: str = ""
    github_url: str = ""
    deployment_url: str = ""
    prototype_path: str | None = None
    documentation_path: str | None = None
    branding_path: str | None = None
    ui_assets_path: str | None = None
    product_brief_path: str | None = None
    roadmap_path: str | None = None
    logo_path: str | None = None
    color_palette_path: str | None = None
    brand_brief_path: str | None = None
    asset_summary: dict[str, int] = field(default_factory=dict)
    vault_initialized: bool = False
    vault_initialized_at: str | None = None
    vault_prompted: bool = False

    @property
    def display_tags(self) -> str:
        return ", ".join(self.tags)

    @property
    def display_stack(self) -> str:
        stack = list(self.tech_stack)
        if self.git_branch:
            dirty = "*" if self.git_dirty else ""
            stack.append(f"git:{self.git_branch}{dirty}")
        return ", ".join(stack)

    @property
    def display_favorite(self) -> str:
        return "★" if self.favorite else ""

    @property
    def display_vault(self) -> str:
        return "Vault" if self.vault_initialized else "Index only"

    @property
    def display_asset_summary(self) -> str:
        if not self.asset_summary:
            return ""
        parts: list[str] = []
        labels = {
            "documents": "docs",
            "logos": "logos",
            "ui_images": "ui",
            "brand_files": "brand",
            "prototype_files": "prototype",
        }
        for key in ("documents", "logos", "ui_images", "brand_files", "prototype_files"):
            count = int(self.asset_summary.get(key, 0) or 0)
            if count:
                parts.append(f"{count} {labels[key]}")
        return ", ".join(parts)

    @property
    def safe_path(self) -> Path:
        return Path(self.path)


@dataclass(slots=True)
class DetectedProject:
    name: str
    path: str
    status: str = "Active"
    tech_stack: list[str] = field(default_factory=list)
    readme_path: str | None = None
    last_modified_at: str | None = None
    folder_size_bytes: int = 0
    file_count: int = 0
    git_branch: str | None = None
    git_dirty: bool | None = None

    # V2 detected product vault metadata.
    brief: str = ""
    stage: str = "Idea"
    product_url: str = ""
    github_url: str = ""
    deployment_url: str = ""
    prototype_path: str | None = None
    documentation_path: str | None = None
    branding_path: str | None = None
    ui_assets_path: str | None = None
    product_brief_path: str | None = None
    roadmap_path: str | None = None
    logo_path: str | None = None
    color_palette_path: str | None = None
    brand_brief_path: str | None = None
    asset_summary: dict[str, int] = field(default_factory=dict)
    vault_initialized: bool = False
