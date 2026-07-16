from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import normalize_path, utc_now

PRODUCT_PROFILE_FILENAME = "product-profile.json"
PRODUCT_VAULT_SCHEMA_VERSION = 2

PRODUCT_DIR = "01_Product"
DOCS_DIR = "02_Documentation"
BRANDING_DIR = "03_Branding"
UI_UX_DIR = "04_UI_UX"
PROTOTYPE_DIR = "05_Prototype"
MARKETING_DIR = "06_Marketing"
ARCHIVE_DIR = "07_Archive"

VAULT_DIRECTORIES: tuple[str, ...] = (
    PRODUCT_DIR,
    DOCS_DIR,
    f"{BRANDING_DIR}/logo",
    UI_UX_DIR,
    f"{UI_UX_DIR}/ui-images",
    f"{UI_UX_DIR}/wireframes",
    f"{UI_UX_DIR}/references",
    PROTOTYPE_DIR,
    f"{PROTOTYPE_DIR}/app",
    MARKETING_DIR,
    ARCHIVE_DIR,
)

DOC_EXTENSIONS = {".md", ".txt", ".pdf", ".doc", ".docx", ".rtf", ".html"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
BRAND_EXTENSIONS = IMAGE_EXTENSIONS | {".md", ".pdf", ".json", ".ase"}
CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".html",
    ".css",
    ".scss",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
}

STARTER_FILES: dict[str, str] = {
    f"{PRODUCT_DIR}/product-brief.md": """# {name} Product Brief

## One-line brief
{brief}

## Problem
Describe the problem this product solves.

## Target users
- Primary user:
- Secondary user:

## Core promise
What result does this product create for the user?

## Current stage
{stage}

## Key modules
- Module 1
- Module 2
- Module 3

## Success criteria
- What must be true for this product to be called successful?
""",
    f"{PRODUCT_DIR}/roadmap.md": """# {name} Roadmap

## Now
- Organize product assets
- Confirm MVP scope

## Next
- Build/test prototype
- Finalize documentation

## Later
- Launch plan
- User feedback loop
""",
    f"{PRODUCT_DIR}/features.md": """# {name} Feature Map

## Must-have
- 

## Should-have
- 

## Later
- 
""",
    f"{PRODUCT_DIR}/status.md": """# {name} Status

- Product status: Active
- Product stage: {stage}
- Last review: {today}

## Latest notes
- 
""",
    f"{DOCS_DIR}/README.md": """# {name} Documentation

Use this folder for everything required to understand, run, maintain, and launch the product.
""",
    f"{DOCS_DIR}/setup-guide.md": """# {name} Setup Guide

## Requirements
- 

## Local setup
1. 

## Environment variables
- 

## Common issues
- 
""",
    f"{DOCS_DIR}/user-guide.md": """# {name} User Guide

## What this product does
{brief}

## Main workflow
1. 

## Frequently asked questions
- 
""",
    f"{DOCS_DIR}/technical-docs.md": """# {name} Technical Docs

## Architecture
- 

## Data model
- 

## Integrations
- 

## Deployment
- 
""",
    f"{DOCS_DIR}/market-ready-plan.md": """# {name} Market-ready Plan

## Positioning
- 

## Launch checklist
- [ ] Logo finalized
- [ ] Color palette finalized
- [ ] Landing page copy ready
- [ ] Demo/prototype ready
- [ ] Documentation ready
""",
    f"{BRANDING_DIR}/brand-brief.md": """# {name} Brand Brief

## Brand feeling
- 

## Personality
- 

## Visual direction
- 

## Do not use
- 
""",
    f"{BRANDING_DIR}/color-palette.md": """# {name} Color Palette

| Role | Color | Hex |
| --- | --- | --- |
| Primary | | # |
| Secondary | | # |
| Background | | # |
| Text | | # |
| Accent | | # |
""",
    f"{BRANDING_DIR}/typography.md": """# {name} Typography

## Primary font
- 

## Secondary font
- 

## Usage rules
- 
""",
    f"{BRANDING_DIR}/logo/README.md": """# {name} Logos

Put logo files here. Supported examples: logo.png, logo.svg, icon.png, app-icon.svg.
""",
    f"{UI_UX_DIR}/design-notes.md": """# {name} UI/UX Notes

## Design goals
- 

## Screens needed
- Dashboard
- Settings
- Onboarding

## UX principles
- 
""",
    f"{UI_UX_DIR}/ui-images/README.md": """# {name} UI Images

Put screenshots, mockups, and exported UI screens here.
""",
    f"{UI_UX_DIR}/wireframes/README.md": """# {name} Wireframes

Put low-fidelity sketches or wireframes here.
""",
    f"{UI_UX_DIR}/references/README.md": """# {name} UI References

Put visual references or inspiration here.
""",
    f"{PROTOTYPE_DIR}/build-notes.md": """# {name} Prototype Build Notes

## Prototype/MVP location
Use the app folder or link this section to the actual working prototype.

## How to run
1. 

## Known gaps
- 
""",
    f"{PROTOTYPE_DIR}/app/.gitkeep": "",
    f"{MARKETING_DIR}/landing-page-copy.md": """# {name} Landing Page Copy

## Hero headline

## Subheadline

## Problem

## Solution

## CTA
""",
    f"{MARKETING_DIR}/pitch.md": """# {name} Pitch

## One sentence
{brief}

## Why now

## Who needs it

## Why it wins
""",
    f"{MARKETING_DIR}/launch-plan.md": """# {name} Launch Plan

## Pre-launch
- [ ] Validate positioning
- [ ] Prepare screenshots
- [ ] Prepare demo

## Launch
- [ ] Publish landing page
- [ ] Share product announcement

## Post-launch
- [ ] Collect user feedback
""",
}


@dataclass(slots=True)
class ProductAssets:
    prototype_path: str | None = None
    documentation_path: str | None = None
    branding_path: str | None = None
    ui_assets_path: str | None = None
    product_brief_path: str | None = None
    roadmap_path: str | None = None
    logo_path: str | None = None
    color_palette_path: str | None = None
    brand_brief_path: str | None = None
    profile_path: str | None = None
    vault_initialized: bool = False
    asset_summary: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class ProductProfile:
    product_name: str
    brief: str = ""
    stage: str = "Idea"
    status: str = "Active"
    tags: list[str] = field(default_factory=list)
    product_url: str = ""
    github_url: str = ""
    deployment_url: str = ""


def default_product_profile(product_name: str, brief: str = "", stage: str = "Idea") -> dict[str, Any]:
    return {
        "schema_version": PRODUCT_VAULT_SCHEMA_VERSION,
        "product_name": product_name,
        "brief": brief,
        "stage": stage,
        "status": "Active",
        "tags": [],
        "product_url": "",
        "github_url": "",
        "deployment_url": "",
        "updated_at": utc_now(),
    }


def initialize_product_vault(
    project_path: str | Path,
    *,
    product_name: str | None = None,
    brief: str = "",
    stage: str = "Idea",
    overwrite: bool = False,
) -> ProductAssets:
    """Create a non-destructive Product Vault structure inside an existing project folder.

    Existing files are kept unless overwrite=True is explicitly supplied.
    """
    root = Path(project_path).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    name = product_name or root.name
    context = {"name": name, "brief": brief or "Describe the product in one or two sentences.", "stage": stage, "today": utc_now()[:10]}

    for rel_dir in VAULT_DIRECTORIES:
        (root / rel_dir).mkdir(parents=True, exist_ok=True)

    for rel_file, template in STARTER_FILES.items():
        file_path = root / rel_file
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite or not file_path.exists():
            file_path.write_text(template.format(**context), encoding="utf-8")

    profile_path = root / PRODUCT_DIR / PRODUCT_PROFILE_FILENAME
    if overwrite or not profile_path.exists():
        profile = default_product_profile(name, brief=brief, stage=stage)
        profile_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")

    return detect_product_assets(root)


def load_product_profile(project_path: str | Path) -> ProductProfile | None:
    root = Path(project_path).expanduser().resolve()
    candidates = [
        root / PRODUCT_DIR / PRODUCT_PROFILE_FILENAME,
        root / PRODUCT_PROFILE_FILENAME,
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        tags = data.get("tags") if isinstance(data, dict) else []
        if not isinstance(tags, list):
            tags = []
        return ProductProfile(
            product_name=str(data.get("product_name") or root.name),
            brief=str(data.get("brief") or ""),
            stage=str(data.get("stage") or "Idea"),
            status=str(data.get("status") or "Active"),
            tags=[str(item).strip() for item in tags if str(item).strip()],
            product_url=str(data.get("product_url") or ""),
            github_url=str(data.get("github_url") or ""),
            deployment_url=str(data.get("deployment_url") or ""),
        )
    return None


def save_product_profile(
    project_path: str | Path,
    *,
    product_name: str,
    brief: str = "",
    stage: str = "Idea",
    status: str = "Active",
    tags: list[str] | None = None,
    product_url: str = "",
    github_url: str = "",
    deployment_url: str = "",
) -> Path:
    root = Path(project_path).expanduser().resolve()
    profile_dir = root / PRODUCT_DIR
    profile_dir.mkdir(parents=True, exist_ok=True)
    profile_path = profile_dir / PRODUCT_PROFILE_FILENAME
    existing: dict[str, Any] = {}
    if profile_path.exists():
        try:
            data = json.loads(profile_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                existing = data
        except Exception:
            existing = {}
    existing.update(
        {
            "schema_version": PRODUCT_VAULT_SCHEMA_VERSION,
            "product_name": product_name,
            "brief": brief,
            "stage": stage,
            "status": status,
            "tags": tags or [],
            "product_url": product_url,
            "github_url": github_url,
            "deployment_url": deployment_url,
            "updated_at": utc_now(),
        }
    )
    profile_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    return profile_path


def detect_product_assets(project_path: str | Path) -> ProductAssets:
    root = Path(project_path).expanduser().resolve()
    docs = _existing_dir(root / DOCS_DIR)
    branding = _existing_dir(root / BRANDING_DIR)
    ui = _existing_dir(root / UI_UX_DIR)
    prototype = _existing_dir(root / PROTOTYPE_DIR)
    product = _existing_dir(root / PRODUCT_DIR)

    product_brief = _first_existing(
        root / PRODUCT_DIR / "product-brief.md",
        root / "product-brief.md",
        root / "README.md",
        root / "readme.md",
    )
    roadmap = _first_existing(root / PRODUCT_DIR / "roadmap.md", root / "roadmap.md")
    color_palette = _first_existing(root / BRANDING_DIR / "color-palette.md", root / "color-palette.md")
    brand_brief = _first_existing(root / BRANDING_DIR / "brand-brief.md", root / "brand-brief.md")
    profile = _first_existing(root / PRODUCT_DIR / PRODUCT_PROFILE_FILENAME, root / PRODUCT_PROFILE_FILENAME)
    logo = _find_logo(root / BRANDING_DIR / "logo") or _find_logo(root / BRANDING_DIR) or _find_logo(root)

    vault_initialized = bool(product and (docs or branding or ui or prototype))
    summary = {
        "documents": _count_files(docs, DOC_EXTENSIONS) if docs else 0,
        "logos": _count_files(root / BRANDING_DIR / "logo", IMAGE_EXTENSIONS) if (root / BRANDING_DIR / "logo").exists() else 0,
        "ui_images": _count_files(root / UI_UX_DIR / "ui-images", IMAGE_EXTENSIONS) if (root / UI_UX_DIR / "ui-images").exists() else 0,
        "brand_files": _count_files(branding, BRAND_EXTENSIONS) if branding else 0,
        "prototype_files": _count_files(prototype, CODE_EXTENSIONS) if prototype else 0,
    }

    return ProductAssets(
        prototype_path=normalize_path(prototype) if prototype else None,
        documentation_path=normalize_path(docs) if docs else None,
        branding_path=normalize_path(branding) if branding else None,
        ui_assets_path=normalize_path(ui) if ui else None,
        product_brief_path=normalize_path(product_brief) if product_brief else None,
        roadmap_path=normalize_path(roadmap) if roadmap else None,
        logo_path=normalize_path(logo) if logo else None,
        color_palette_path=normalize_path(color_palette) if color_palette else None,
        brand_brief_path=normalize_path(brand_brief) if brand_brief else None,
        profile_path=normalize_path(profile) if profile else None,
        vault_initialized=vault_initialized,
        asset_summary=summary,
    )


def _existing_dir(path: Path) -> Path | None:
    return path if path.exists() and path.is_dir() else None


def _first_existing(*paths: Path) -> Path | None:
    for path in paths:
        if path.exists() and path.is_file():
            return path
    return None


def _find_logo(folder: Path) -> Path | None:
    if not folder.exists() or not folder.is_dir():
        return None
    patterns = ("logo", "icon", "mark", "brand")
    candidates: list[Path] = []
    try:
        for item in folder.iterdir():
            if item.is_file() and item.suffix.lower() in IMAGE_EXTENSIONS:
                candidates.append(item)
    except OSError:
        return None
    if not candidates:
        return None
    candidates.sort(key=lambda p: (not any(token in p.stem.lower() for token in patterns), p.name.casefold()))
    return candidates[0]


def _count_files(folder: Path | None, extensions: set[str]) -> int:
    if not folder or not folder.exists() or not folder.is_dir():
        return 0
    count = 0
    for path in folder.rglob("*"):
        try:
            if path.is_file() and path.suffix.lower() in extensions:
                count += 1
        except OSError:
            continue
    return count


def safe_filename(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]+", "-", value.strip())
    value = re.sub(r"\s+", " ", value)
    return value.strip(" .")
