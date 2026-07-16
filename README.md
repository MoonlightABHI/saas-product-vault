# SaaS Product Vault 2.0

A local desktop command center for managing many SaaS/product folders. It indexes your projects, watches for newly added folders, opens them instantly, and can turn each project into a structured **Product Vault** with documentation, branding, UI/UX assets, prototype/MVP files, marketing files, product briefs, links, stages, and notes.

The app is designed for this folder style:

```text
Main SaaS Folder/
  Nebula Game/
  Table AI Reviewer/
  ResourceBrain AI/
  TaxBridge AI/
```

Select the main folder once. Every direct subfolder becomes a product in the app. When you add a new folder inside the main folder, the app detects it automatically and offers to initialize a full Product Vault structure for it.

## What V2 adds

V1 was a folder indexer and launcher. V2 turns it into a local product operating system.

- Product Profile page for every indexed folder
- Product name, short brief, status, product stage, tags, and notes
- Product stages: Idea, Research, Prompt Ready, Prototype, MVP, Working Product, Testing, Ready for Launch, Launched, Paused, Archived
- Product Vault initializer that creates a clean folder system inside each project
- Automatic Product Vault detection for existing structured folders
- Automatic asset detection for docs, logos, color palettes, brand briefs, UI images, prototype folders, roadmaps, and product briefs
- Product URLs, GitHub URLs, deployment URLs, and prototype path tracking
- Product Vault Inbox for folders that are indexed but not yet initialized
- `01_Product/product-profile.json` sync for portable product metadata
- CLI `--init-vault` option for batch initialization
- JSON/CSV export with all product profile and asset fields
- V1 database migration support

## Product Vault folder structure

When you initialize a Product Vault, the app creates this non-destructive structure inside the selected product folder:

```text
Product Name/
  01_Product/
    product-profile.json
    product-brief.md
    roadmap.md
    features.md
    status.md

  02_Documentation/
    README.md
    setup-guide.md
    user-guide.md
    technical-docs.md
    market-ready-plan.md

  03_Branding/
    brand-brief.md
    color-palette.md
    typography.md
    logo/
      README.md

  04_UI_UX/
    design-notes.md
    ui-images/
      README.md
    wireframes/
      README.md
    references/
      README.md

  05_Prototype/
    build-notes.md
    app/
      .gitkeep

  06_Marketing/
    landing-page-copy.md
    pitch.md
    launch-plan.md

  07_Archive/
```

Existing files are not overwritten during normal initialization.

## Core features

- Desktop GUI built with Python standard library `tkinter`
- Persistent SQLite database
- Automatic folder watcher with no external dependency
- Search by product name, path, status, stage, brief, tags, notes, stack, links, assets, or Git branch
- Favorites
- Status values: Active, Planning, Building, Blocked, Testing, Ready, Launched, Paused, Completed, Archived
- Tags and project notes
- Product brief and stage tracking
- Recently opened tracking
- Missing folder detection instead of silent deletion
- Open project folder in File Explorer/Finder/file manager
- Open project in VS Code through the `code` command
- Open terminal in the project folder
- Open detected README, product brief, roadmap, documentation, prototype, branding, logo, color palette, brand brief, and UI/UX folders
- Create a new product folder from inside the app
- Detected tech stack from files such as `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, `go.mod`, `Cargo.toml`, and more
- Optional Git branch and dirty status detection
- Export index to JSON or CSV
- CLI scan/export/init mode
- Automated unit tests for scanner, database, vault structure, migration, and sync service

## Requirements

- Python 3.10 or newer
- No required third-party runtime packages

`tkinter` is included with most standard Python installs. On some Linux systems, it is a separate OS package such as `python3-tk`.

## Run from source

Open a terminal in this folder and run:

```bash
python -m saas_project_indexer
```

Or:

```bash
python run_app.py
```

## First use

1. Open the app.
2. Click **Select Main Folder**.
3. Select the folder that contains all your SaaS/product folders.
4. The app indexes each subfolder as one product.
5. Select a product to view its profile.
6. Click **Initialize Vault** to create product documentation, branding, UI/UX, prototype, marketing, and archive folders.
7. Keep the app open. When you add a new folder inside the main folder, it appears automatically and the app asks whether to initialize it as a Product Vault.

## Product Vault Inbox

The **Vault Inbox** shows product folders that are indexed but still only have a plain folder reference. Use it to batch-convert several products into full Product Vaults.

## Auto-detection details

The live watcher checks the selected root folder on a configurable interval. Default interval: 2 seconds.

It is dependency-free, so it works even when OS-level file notification libraries are not installed. You can change the interval and scan depth from **Tools > Settings**.

The scanner detects:

- Product Vault folders
- Product profile JSON
- Product brief
- Roadmap
- README/docs folder
- Branding folder
- Logo files
- Color palette file
- Brand brief
- UI/UX folder and UI images
- Prototype/MVP folder
- Tech stack markers
- Git branch/dirty state

## CLI usage

Scan a folder into the database:

```bash
python -m saas_project_indexer --scan "D:\My SaaS Projects"
```

Scan and initialize Product Vault folders for all detected projects that do not already have them:

```bash
python -m saas_project_indexer --scan "D:\My SaaS Projects" --init-vault
```

Export current database to JSON:

```bash
python -m saas_project_indexer --export-json product-vault-index.json
```

Export current database to CSV:

```bash
python -m saas_project_indexer --export-csv product-vault-index.csv
```

Use a custom database path:

```bash
python -m saas_project_indexer --db ./products.sqlite3 --scan ./MyProjects --init-vault --export-json ./index.json
```

## Build a standalone desktop executable

Install PyInstaller only for building:

```bash
python -m pip install pyinstaller
python build_app.py
```

The output will appear inside the `dist/` folder.

Notes:

- Build the executable on the same OS you want to run it on.
- For Windows, run the build command on Windows to get a Windows `.exe`.
- For macOS, run it on macOS to get a macOS app bundle.
- For Linux, run it on Linux.

## Where data is stored

By default, the app stores its SQLite database in the normal application-data location for your OS:

- Windows: `%APPDATA%/SaaSProjectIndexer/projects.sqlite3`
- macOS: `~/Library/Application Support/SaaSProjectIndexer/projects.sqlite3`
- Linux: `~/.local/share/SaaSProjectIndexer/projects.sqlite3`

Your project folders are not copied or moved. The database stores references, product profile metadata, notes, tags, links, status, stage, and detected asset paths.

## Development tests

Run:

```bash
python -m unittest discover -s tests
```

Current test coverage includes:

- project folder detection
- stack detection
- automatic sync when a new folder is added
- Product Vault initialization
- asset detection
- product profile import/export
- SQLite persistence
- V1-to-V2 schema migration
- missing folder behavior

## Important behavior

When a project folder is removed from disk, the app marks it as **missing**. It does not delete the saved notes/tags/status/brief automatically. You can remove missing references manually from the detail panel.
