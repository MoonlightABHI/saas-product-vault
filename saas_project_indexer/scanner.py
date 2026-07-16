from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .models import DetectedProject, normalize_path, utc_now
from .vault import detect_product_assets, load_product_profile

IGNORED_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".turbo",
    ".cache",
    "target",
}

TECH_MARKERS: dict[str, tuple[str, ...]] = {
    "package.json": ("Node.js",),
    "pnpm-lock.yaml": ("pnpm",),
    "yarn.lock": ("Yarn",),
    "package-lock.json": ("npm",),
    "vite.config.js": ("Vite",),
    "vite.config.ts": ("Vite",),
    "next.config.js": ("Next.js",),
    "next.config.mjs": ("Next.js",),
    "next.config.ts": ("Next.js",),
    "requirements.txt": ("Python",),
    "pyproject.toml": ("Python",),
    "setup.py": ("Python",),
    "Pipfile": ("Python",),
    "manage.py": ("Django",),
    "app.py": ("Python",),
    "main.py": ("Python",),
    "Cargo.toml": ("Rust",),
    "go.mod": ("Go",),
    "pom.xml": ("Java", "Maven"),
    "build.gradle": ("Java", "Gradle"),
    "build.gradle.kts": ("Java", "Gradle"),
    "composer.json": ("PHP",),
    "Gemfile": ("Ruby",),
    "Dockerfile": ("Docker",),
    "docker-compose.yml": ("Docker Compose",),
    "docker-compose.yaml": ("Docker Compose",),
    "README.md": ("Docs",),
    "readme.md": ("Docs",),
}

PACKAGE_JSON_FRAMEWORKS = {
    "next": "Next.js",
    "react": "React",
    "vue": "Vue",
    "svelte": "Svelte",
    "@angular/core": "Angular",
    "express": "Express",
    "fastify": "Fastify",
    "nestjs": "NestJS",
    "@nestjs/core": "NestJS",
    "typescript": "TypeScript",
    "tailwindcss": "Tailwind CSS",
    "prisma": "Prisma",
    "supabase": "Supabase",
    "firebase": "Firebase",
}


@dataclass(slots=True)
class ScanOptions:
    root_folder: str
    depth: int = 1
    include_hidden: bool = False
    max_files_for_metadata: int = 5000
    read_git: bool = True


class ProjectScanner:
    """Scans a root folder and turns subfolders into indexed projects."""

    def __init__(self, options: ScanOptions):
        self.options = options
        self.root_path = Path(options.root_folder).expanduser().resolve()

    def scan(self) -> list[DetectedProject]:
        if not self.root_path.exists() or not self.root_path.is_dir():
            return []

        projects: list[DetectedProject] = []
        for folder in self._candidate_folders(self.root_path, self.options.depth):
            projects.append(self._inspect_project(folder))
        projects.sort(key=lambda item: item.name.casefold())
        return projects

    def root_signature(self) -> tuple[tuple[str, float], ...]:
        """Lightweight signature for watcher polling."""
        if not self.root_path.exists() or not self.root_path.is_dir():
            return tuple()
        rows: list[tuple[str, float]] = []
        for folder in self._candidate_folders(self.root_path, self.options.depth):
            try:
                rows.append((str(folder), folder.stat().st_mtime))
            except OSError:
                continue
        rows.sort()
        return tuple(rows)

    def _candidate_folders(self, root: Path, depth: int) -> Iterator[Path]:
        if depth <= 1:
            for item in root.iterdir():
                if item.is_dir() and self._accept_dir(item):
                    yield item
            return

        # Depth-limited walk. A folder is considered a project if it is below root.
        # This supports optional organization folders while avoiding huge traversals.
        root_depth = len(root.parts)
        for current, dirs, _files in os.walk(root):
            current_path = Path(current)
            rel_depth = len(current_path.parts) - root_depth
            dirs[:] = [d for d in dirs if self._accept_dir(current_path / d)]
            if rel_depth >= depth:
                dirs[:] = []
            if rel_depth >= 1:
                yield current_path

    def _accept_dir(self, path: Path) -> bool:
        name = path.name
        if not self.options.include_hidden and name.startswith("."):
            return False
        if name in IGNORED_DIR_NAMES:
            return False
        return True

    def _inspect_project(self, folder: Path) -> DetectedProject:
        tech_stack: list[str] = []
        readme_path: str | None = None
        folder_size = 0
        file_count = 0
        latest_mtime = 0.0
        marker_names: set[str] = set()

        for current, dirs, files in os.walk(folder):
            current_path = Path(current)
            dirs[:] = [d for d in dirs if d not in IGNORED_DIR_NAMES and (self.options.include_hidden or not d.startswith("."))]
            for filename in files:
                if file_count >= self.options.max_files_for_metadata:
                    dirs[:] = []
                    break
                file_path = current_path / filename
                try:
                    stat = file_path.stat()
                except OSError:
                    continue
                file_count += 1
                folder_size += stat.st_size
                latest_mtime = max(latest_mtime, stat.st_mtime)
                marker_names.add(filename)
                if filename.lower() == "readme.md" and readme_path is None:
                    readme_path = normalize_path(file_path)

        for marker in sorted(marker_names, key=str.casefold):
            for tech in TECH_MARKERS.get(marker, ()):
                self._append_unique(tech_stack, tech)

        package_json = folder / "package.json"
        if package_json.exists():
            self._inspect_package_json(package_json, tech_stack)

        git_branch = None
        git_dirty = None
        if self.options.read_git and (folder / ".git").exists():
            git_branch, git_dirty = self._read_git(folder)
            self._append_unique(tech_stack, "Git")

        assets = detect_product_assets(folder)
        if assets.vault_initialized:
            self._append_unique(tech_stack, "Product Vault")
        profile = load_product_profile(folder)

        last_modified_at = utc_now()
        if latest_mtime:
            # ISO in UTC without depending on local timezone.
            from datetime import datetime, timezone

            last_modified_at = datetime.fromtimestamp(latest_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        return DetectedProject(
            name=profile.product_name if profile else folder.name,
            path=normalize_path(folder),
            status=profile.status if profile else "Active",
            tech_stack=tech_stack,
            readme_path=readme_path,
            last_modified_at=last_modified_at,
            folder_size_bytes=folder_size,
            file_count=file_count,
            git_branch=git_branch,
            git_dirty=git_dirty,
            brief=profile.brief if profile else "",
            stage=profile.stage if profile else "Idea",
            product_url=profile.product_url if profile else "",
            github_url=profile.github_url if profile else "",
            deployment_url=profile.deployment_url if profile else "",
            prototype_path=assets.prototype_path,
            documentation_path=assets.documentation_path,
            branding_path=assets.branding_path,
            ui_assets_path=assets.ui_assets_path,
            product_brief_path=assets.product_brief_path,
            roadmap_path=assets.roadmap_path,
            logo_path=assets.logo_path,
            color_palette_path=assets.color_palette_path,
            brand_brief_path=assets.brand_brief_path,
            asset_summary=assets.asset_summary,
            vault_initialized=assets.vault_initialized,
        )

    def _inspect_package_json(self, package_json: Path, tech_stack: list[str]) -> None:
        try:
            data = json.loads(package_json.read_text(encoding="utf-8"))
        except Exception:
            return
        deps = {}
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            if isinstance(data.get(key), dict):
                deps.update(data[key])
        for package, label in PACKAGE_JSON_FRAMEWORKS.items():
            if package in deps:
                self._append_unique(tech_stack, label)
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            script_blob = " ".join(str(v) for v in scripts.values()).lower()
            if "electron" in script_blob:
                self._append_unique(tech_stack, "Electron")

    def _read_git(self, folder: Path) -> tuple[str | None, bool | None]:
        try:
            branch = subprocess.run(
                ["git", "-C", str(folder), "rev-parse", "--abbrev-ref", "HEAD"],
                check=False,
                capture_output=True,
                text=True,
                timeout=1.5,
            ).stdout.strip()
            status = subprocess.run(
                ["git", "-C", str(folder), "status", "--porcelain"],
                check=False,
                capture_output=True,
                text=True,
                timeout=1.5,
            ).stdout.strip()
            return branch or None, bool(status)
        except Exception:
            return None, None

    @staticmethod
    def _append_unique(values: list[str], value: str) -> None:
        if value and value not in values:
            values.append(value)
