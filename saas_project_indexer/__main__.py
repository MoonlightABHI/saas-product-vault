from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .exporter import export_csv, export_json
from .scanner import ProjectScanner, ScanOptions
from .storage import SQLiteStore
from .ui import run_app
from .vault import initialize_product_vault


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SaaS Product Vault Indexer")
    parser.add_argument("--db", help="Optional path to the SQLite database.")
    parser.add_argument("--scan", help="Scan a root folder without opening the GUI.")
    parser.add_argument("--depth", type=int, default=1, help="Scan depth for --scan. Default: 1")
    parser.add_argument("--init-vault", action="store_true", help="After --scan, initialize Product Vault folders for detected projects that do not have them.")
    parser.add_argument("--export-json", help="Export the current database to JSON and exit.")
    parser.add_argument("--export-csv", help="Export the current database to CSV and exit.")
    args = parser.parse_args(argv)

    db_path = Path(args.db).expanduser().resolve() if args.db else None
    store = SQLiteStore(db_path) if (args.scan or args.export_json or args.export_csv) else None
    try:
        if args.scan:
            store.set_root_folder(args.scan)  # type: ignore[union-attr]
            scanner = ProjectScanner(ScanOptions(root_folder=args.scan, depth=args.depth))
            detected = scanner.scan()
            new, updated, missing = store.upsert_detected_projects(detected, root_folder=args.scan)  # type: ignore[union-attr]
            print(f"Scanned {len(detected)} projects. New: {new}. Updated: {updated}. Missing: {missing}.")
            if args.init_vault:
                initialized = 0
                for project in store.list_projects(include_missing=False):  # type: ignore[union-attr]
                    if project.vault_initialized:
                        continue
                    assets = initialize_product_vault(project.path, product_name=project.name, brief=project.brief, stage=project.stage)
                    store.update_project_asset_fields(  # type: ignore[union-attr]
                        project.id,  # type: ignore[arg-type]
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
                        vault_initialized=True,
                    )
                    initialized += 1
                print(f"Initialized Product Vault folders for {initialized} project(s).")
        if args.export_json:
            projects = store.list_projects(include_missing=True)  # type: ignore[union-attr]
            export_json(projects, args.export_json)
            print(f"Exported {len(projects)} projects to {args.export_json}")
        if args.export_csv:
            projects = store.list_projects(include_missing=True)  # type: ignore[union-attr]
            export_csv(projects, args.export_csv)
            print(f"Exported {len(projects)} projects to {args.export_csv}")
        if args.scan or args.export_json or args.export_csv:
            return 0
    finally:
        if store is not None:
            store.close()

    run_app(db_path=db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
