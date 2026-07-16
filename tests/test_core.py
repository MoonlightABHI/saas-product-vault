from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from saas_project_indexer.exporter import export_json
from saas_project_indexer.scanner import ProjectScanner, ScanOptions
from saas_project_indexer.storage import SQLiteStore
from saas_project_indexer.vault import detect_product_assets, initialize_product_vault, load_product_profile, save_product_profile
from saas_project_indexer.watcher import ProjectIndexService


class ProjectIndexerCoreTests(unittest.TestCase):
    def test_scanner_detects_direct_project_folders_and_stack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nebula = root / "Nebula Game"
            nebula.mkdir()
            (nebula / "package.json").write_text(
                json.dumps({"dependencies": {"next": "latest", "react": "latest", "typescript": "latest"}}),
                encoding="utf-8",
            )
            table = root / "Table AI Reviewer"
            table.mkdir()
            (table / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
            hidden = root / ".hidden"
            hidden.mkdir()

            projects = ProjectScanner(ScanOptions(root_folder=str(root), depth=1)).scan()
            names = {project.name for project in projects}
            self.assertEqual(names, {"Nebula Game", "Table AI Reviewer"})
            nebula_project = next(project for project in projects if project.name == "Nebula Game")
            self.assertIn("Next.js", nebula_project.tech_stack)
            self.assertIn("React", nebula_project.tech_stack)
            self.assertIn("TypeScript", nebula_project.tech_stack)

    def test_store_persists_user_fields_and_missing_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            root.mkdir()
            project = root / "TaxBridge AI"
            project.mkdir()
            db = Path(tmp) / "test.sqlite3"
            store = SQLiteStore(db)
            try:
                detected = ProjectScanner(ScanOptions(root_folder=str(root))).scan()
                new, updated, missing = store.upsert_detected_projects(detected, root_folder=root)
                self.assertEqual((new, missing), (1, 0))
                record = store.search_projects("taxbridge")[0]
                self.assertFalse(record.favorite)

                store.update_project_user_fields(
                    record.id,
                    favorite=True,
                    status="Planning",
                    stage="Prototype",
                    tags="tax, india",
                    notes="B2C tax SaaS",
                    brief="AI-assisted tax filing helper",
                    github_url="https://github.com/example/taxbridge",
                )
                updated_record = store.search_projects("india")[0]
                self.assertTrue(updated_record.favorite)
                self.assertEqual(updated_record.status, "Planning")
                self.assertEqual(updated_record.stage, "Prototype")
                self.assertEqual(updated_record.tags, ["tax", "india"])
                self.assertIn("B2C", updated_record.notes)
                self.assertIn("tax filing", updated_record.brief)
                self.assertEqual(updated_record.github_url, "https://github.com/example/taxbridge")

                project.rmdir()
                detected = ProjectScanner(ScanOptions(root_folder=str(root))).scan()
                _new, _updated, missing = store.upsert_detected_projects(detected, root_folder=root)
                self.assertEqual(missing, 1)
                missing_record = store.list_projects(include_missing=True)[0]
                self.assertTrue(missing_record.missing)
            finally:
                store.close()

    def test_service_sync_picks_up_new_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            root.mkdir()
            db = Path(tmp) / "test.sqlite3"
            store = SQLiteStore(db)
            service = ProjectIndexService(store)
            try:
                service.set_root_folder(root)
                self.assertEqual(len(store.list_projects()), 0)
                (root / "ResourceBrain AI").mkdir()
                result = service.sync_now()
                self.assertEqual(result.total, 1)
                self.assertEqual(result.new, 1)
                self.assertEqual(store.list_projects()[0].name, "ResourceBrain AI")
            finally:
                service.stop_watcher()
                store.close()

    def test_product_vault_initialization_creates_standard_structure_and_detects_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "Nebula Game"
            project.mkdir()
            initialize_product_vault(project, product_name="Nebula Game", brief="Gamified coding SaaS", stage="MVP")
            (project / "03_Branding" / "logo" / "logo.svg").write_text("<svg />", encoding="utf-8")
            (project / "04_UI_UX" / "ui-images" / "dashboard.png").write_bytes(b"fake")

            self.assertTrue((project / "01_Product" / "product-brief.md").exists())
            self.assertTrue((project / "02_Documentation" / "technical-docs.md").exists())
            self.assertTrue((project / "03_Branding" / "color-palette.md").exists())
            self.assertTrue((project / "05_Prototype" / "app").is_dir())

            assets = detect_product_assets(project)
            self.assertTrue(assets.vault_initialized)
            self.assertIsNotNone(assets.product_brief_path)
            self.assertIsNotNone(assets.documentation_path)
            self.assertTrue(str(assets.logo_path).endswith("logo.svg"))
            self.assertEqual(assets.asset_summary["ui_images"], 1)

    def test_scanner_and_store_capture_product_profile_and_asset_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            root.mkdir()
            project = root / "Table AI Reviewer"
            project.mkdir()
            initialize_product_vault(project, product_name="Table AI Reviewer", brief="Reviews tables with AI", stage="Prototype")
            save_product_profile(
                project,
                product_name="Table AI Reviewer",
                brief="Reviews tables with AI",
                stage="Prototype",
                status="Building",
                tags=["ai", "tables"],
                product_url="https://example.com/table-ai",
                github_url="https://github.com/example/table-ai",
                deployment_url="https://table-ai.example.com",
            )

            detected = ProjectScanner(ScanOptions(root_folder=root)).scan()
            self.assertEqual(len(detected), 1)
            self.assertTrue(detected[0].vault_initialized)
            self.assertIn("Product Vault", detected[0].tech_stack)
            self.assertEqual(detected[0].brief, "Reviews tables with AI")
            self.assertEqual(detected[0].stage, "Prototype")

            store = SQLiteStore(Path(tmp) / "test.sqlite3")
            try:
                store.upsert_detected_projects(detected, root_folder=root)
                record = store.search_projects("tables")[0]
                self.assertTrue(record.vault_initialized)
                self.assertEqual(record.status, "Building")
                self.assertEqual(record.product_url, "https://example.com/table-ai")
                self.assertIsNotNone(record.documentation_path)
                self.assertIsNotNone(record.branding_path)
                output = Path(tmp) / "export.json"
                export_json([record], output)
                exported = json.loads(output.read_text(encoding="utf-8"))[0]
                self.assertTrue(exported["vault_initialized"])
                self.assertEqual(exported["stage"], "Prototype")
            finally:
                store.close()

    def test_store_migrates_v1_database_to_v2_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "old.sqlite3"
            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE projects (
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
                """
            )
            conn.close()

            store = SQLiteStore(db)
            try:
                columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(projects)").fetchall()}
                self.assertIn("brief", columns)
                self.assertIn("vault_initialized", columns)
                self.assertIn("documentation_path", columns)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
