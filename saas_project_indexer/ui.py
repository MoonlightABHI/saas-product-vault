from __future__ import annotations

import queue
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import __app_name__, __version__
from .exporter import export_csv, export_json
from .launchers import open_folder, open_path, open_terminal, open_url, open_vscode
from .models import ProjectRecord, normalize_path, split_tags
from .storage import DEFAULT_STATUSES, PRODUCT_STAGES, SQLiteStore
from .utils import human_bytes, human_date
from .vault import detect_product_assets, initialize_product_vault, safe_filename, save_product_profile
from .watcher import ProjectIndexService


class ProjectIndexerApp(tk.Tk):
    def __init__(self, db_path: str | Path | None = None):
        super().__init__()
        self.title(f"{__app_name__} {__version__}")
        self.minsize(1220, 760)
        self.geometry("1460x860")

        self.store = SQLiteStore(db_path)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.service = ProjectIndexService(
            self.store,
            on_scan=lambda payload: self.events.put(("scan", payload)),
            on_error=lambda exc: self.events.put(("error", exc)),
        )

        self.project_rows: dict[int, ProjectRecord] = {}
        self.selected_project_id: int | None = None
        self._loading_details = False
        self._prompting_vault = False

        self.search_var = tk.StringVar()
        self.root_var = tk.StringVar(value=self.store.get_root_folder() or "No root folder selected")
        self.status_var = tk.StringVar(value="Ready")
        self.show_missing_var = tk.BooleanVar(value=True)
        self.sort_var = tk.StringVar(value="Favorite then name")
        self.detail_name_var = tk.StringVar(value="Select a project")
        self.detail_path_var = tk.StringVar(value="")
        self.detail_meta_var = tk.StringVar(value="")
        self.vault_status_var = tk.StringVar(value="")
        self.asset_summary_var = tk.StringVar(value="")
        self.favorite_var = tk.BooleanVar(value=False)
        self.status_choice_var = tk.StringVar(value="Active")
        self.stage_choice_var = tk.StringVar(value="Idea")
        self.tags_var = tk.StringVar(value="")
        self.product_url_var = tk.StringVar(value="")
        self.github_url_var = tk.StringVar(value="")
        self.deployment_url_var = tk.StringVar(value="")
        self.prototype_path_var = tk.StringVar(value="")

        self._build_menu()
        self._build_ui()
        self._wire_events()
        self._load_projects()

        self.service.restart_watcher()
        if self.store.get_root_folder():
            self.service.sync_in_background()

        self.after(250, self._pump_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="Select Root Folder", command=self.select_root_folder)
        file_menu.add_command(label="Refresh Index", command=self.refresh_index)
        file_menu.add_separator()
        file_menu.add_command(label="Export JSON", command=self.export_projects_json)
        file_menu.add_command(label="Export CSV", command=self.export_projects_csv)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        project_menu = tk.Menu(menubar, tearoff=False)
        project_menu.add_command(label="New Product Folder", command=self.create_project_folder)
        project_menu.add_command(label="Initialize Product Vault", command=self.initialize_selected_vault)
        project_menu.add_separator()
        project_menu.add_command(label="Open Folder", command=self.open_selected_folder)
        project_menu.add_command(label="Open in VS Code", command=self.open_selected_vscode)
        project_menu.add_command(label="Open Terminal", command=self.open_selected_terminal)
        project_menu.add_command(label="Open README", command=self.open_selected_readme)
        project_menu.add_separator()
        project_menu.add_command(label="Open Documentation", command=lambda: self.open_selected_asset("documentation_path", "documentation"))
        project_menu.add_command(label="Open Branding", command=lambda: self.open_selected_asset("branding_path", "branding"))
        project_menu.add_command(label="Open UI/UX Assets", command=lambda: self.open_selected_asset("ui_assets_path", "UI/UX assets"))
        project_menu.add_command(label="Open Prototype", command=lambda: self.open_selected_asset("prototype_path", "prototype"))
        project_menu.add_separator()
        project_menu.add_command(label="Toggle Favorite", command=self.toggle_favorite)
        project_menu.add_command(label="Remove Missing Reference", command=self.remove_selected_reference)
        menubar.add_cascade(label="Project", menu=project_menu)

        tools_menu = tk.Menu(menubar, tearoff=False)
        tools_menu.add_command(label="Product Vault Inbox", command=self.open_vault_inbox)
        tools_menu.add_command(label="Settings", command=self.open_settings_dialog)
        menubar.add_cascade(label="Tools", menu=tools_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label="About", command=self.show_about)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.config(menu=menubar)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=10)
        outer.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(outer)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        toolbar.columnconfigure(1, weight=1)
        ttk.Button(toolbar, text="Select Main Folder", command=self.select_root_folder).grid(row=0, column=0, padx=(0, 8))
        ttk.Label(toolbar, textvariable=self.root_var, anchor="w").grid(row=0, column=1, sticky="ew")
        ttk.Button(toolbar, text="Refresh", command=self.refresh_index).grid(row=0, column=2, padx=(8, 0))
        ttk.Button(toolbar, text="New Product", command=self.create_project_folder).grid(row=0, column=3, padx=(8, 0))
        ttk.Button(toolbar, text="Vault Inbox", command=self.open_vault_inbox).grid(row=0, column=4, padx=(8, 0))
        ttk.Button(toolbar, text="Settings", command=self.open_settings_dialog).grid(row=0, column=5, padx=(8, 0))

        filter_bar = ttk.Frame(outer)
        filter_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        filter_bar.columnconfigure(1, weight=1)
        ttk.Label(filter_bar, text="Search").grid(row=0, column=0, padx=(0, 6))
        self.search_entry = ttk.Entry(filter_bar, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Label(filter_bar, text="Sort").grid(row=0, column=2, padx=(0, 6))
        sort_box = ttk.Combobox(
            filter_bar,
            textvariable=self.sort_var,
            width=22,
            state="readonly",
            values=["Favorite then name", "Product stage", "Vault status", "Recently opened", "Last modified", "Status", "Tech stack"],
        )
        sort_box.grid(row=0, column=3, padx=(0, 8))
        ttk.Checkbutton(filter_bar, text="Show missing folders", variable=self.show_missing_var, command=self._load_projects).grid(row=0, column=4)

        paned = ttk.PanedWindow(outer, orient=tk.HORIZONTAL)
        paned.grid(row=2, column=0, sticky="nsew")

        list_frame = ttk.Frame(paned)
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        paned.add(list_frame, weight=3)

        columns = ("favorite", "name", "stage", "status", "vault", "tags", "assets", "stack", "modified", "path")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        headings = {
            "favorite": "★",
            "name": "Product",
            "stage": "Stage",
            "status": "Status",
            "vault": "Vault",
            "tags": "Tags",
            "assets": "Assets",
            "stack": "Detected Stack",
            "modified": "Modified",
            "path": "Path",
        }
        for key, text in headings.items():
            self.tree.heading(key, text=text)
        self.tree.column("favorite", width=42, anchor="center", stretch=False)
        self.tree.column("name", width=190, anchor="w")
        self.tree.column("stage", width=125, anchor="w", stretch=False)
        self.tree.column("status", width=95, anchor="w", stretch=False)
        self.tree.column("vault", width=88, anchor="w", stretch=False)
        self.tree.column("tags", width=150, anchor="w")
        self.tree.column("assets", width=145, anchor="w")
        self.tree.column("stack", width=170, anchor="w")
        self.tree.column("modified", width=120, anchor="w", stretch=False)
        self.tree.column("path", width=360, anchor="w")
        self.tree.tag_configure("missing", foreground="#777777")
        self.tree.tag_configure("unvaulted", foreground="#8a5a00")
        self.tree.grid(row=0, column=0, sticky="nsew")

        yscroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=yscroll.set)

        detail_frame = ttk.Frame(paned, padding=(12, 0, 0, 0))
        detail_frame.rowconfigure(4, weight=1)
        detail_frame.columnconfigure(0, weight=1)
        paned.add(detail_frame, weight=2)

        ttk.Label(detail_frame, textvariable=self.detail_name_var, font=("TkDefaultFont", 15, "bold")).grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(detail_frame, textvariable=self.detail_path_var, wraplength=520).grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(detail_frame, textvariable=self.detail_meta_var, wraplength=520).grid(row=2, column=0, sticky="ew", pady=(0, 10))

        button_grid = ttk.Frame(detail_frame)
        button_grid.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        for col in range(4):
            button_grid.columnconfigure(col, weight=1)
        ttk.Button(button_grid, text="Open Folder", command=self.open_selected_folder).grid(row=0, column=0, sticky="ew", padx=(0, 4), pady=(0, 6))
        ttk.Button(button_grid, text="VS Code", command=self.open_selected_vscode).grid(row=0, column=1, sticky="ew", padx=4, pady=(0, 6))
        ttk.Button(button_grid, text="Terminal", command=self.open_selected_terminal).grid(row=0, column=2, sticky="ew", padx=4, pady=(0, 6))
        ttk.Button(button_grid, text="Save Profile", command=self.save_details).grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=(0, 6))
        ttk.Button(button_grid, text="Initialize Vault", command=self.initialize_selected_vault).grid(row=1, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(button_grid, text="Open Docs", command=lambda: self.open_selected_asset("documentation_path", "documentation")).grid(row=1, column=1, sticky="ew", padx=4)
        ttk.Button(button_grid, text="Open Prototype", command=lambda: self.open_selected_asset("prototype_path", "prototype")).grid(row=1, column=2, sticky="ew", padx=4)
        ttk.Button(button_grid, text="Open Branding", command=lambda: self.open_selected_asset("branding_path", "branding")).grid(row=1, column=3, sticky="ew", padx=(4, 0))

        notebook = ttk.Notebook(detail_frame)
        notebook.grid(row=4, column=0, sticky="nsew")
        detail_frame.rowconfigure(4, weight=1)

        overview = ttk.Frame(notebook, padding=10)
        overview.columnconfigure(1, weight=1)
        overview.rowconfigure(5, weight=1)
        notebook.add(overview, text="Overview")

        ttk.Checkbutton(overview, text="Favorite", variable=self.favorite_var).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(overview, text="Status").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Combobox(overview, textvariable=self.status_choice_var, values=DEFAULT_STATUSES, state="readonly").grid(row=1, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(overview, text="Product stage").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Combobox(overview, textvariable=self.stage_choice_var, values=PRODUCT_STAGES, state="readonly").grid(row=2, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(overview, text="Tags").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Entry(overview, textvariable=self.tags_var).grid(row=3, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(overview, text="Brief").grid(row=4, column=0, columnspan=2, sticky="w")
        self.brief_text = tk.Text(overview, height=8, wrap="word", undo=True)
        self.brief_text.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(4, 0))

        vault = ttk.Frame(notebook, padding=10)
        vault.columnconfigure(0, weight=1)
        vault.rowconfigure(4, weight=1)
        notebook.add(vault, text="Vault & Assets")
        ttk.Label(vault, textvariable=self.vault_status_var, wraplength=520, font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(vault, textvariable=self.asset_summary_var, wraplength=520).grid(row=1, column=0, sticky="ew", pady=(0, 10))
        asset_buttons = ttk.Frame(vault)
        asset_buttons.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        for col in range(3):
            asset_buttons.columnconfigure(col, weight=1)
        buttons = [
            ("Product Brief", "product_brief_path", "product brief"),
            ("Roadmap", "roadmap_path", "roadmap"),
            ("README", "readme_path", "README"),
            ("Documentation", "documentation_path", "documentation"),
            ("Prototype", "prototype_path", "prototype"),
            ("UI/UX", "ui_assets_path", "UI/UX assets"),
            ("Branding", "branding_path", "branding"),
            ("Logo", "logo_path", "logo"),
            ("Color Palette", "color_palette_path", "color palette"),
            ("Brand Brief", "brand_brief_path", "brand brief"),
        ]
        for index, (text, attr, label) in enumerate(buttons):
            ttk.Button(asset_buttons, text=text, command=lambda a=attr, l=label: self.open_selected_asset(a, l)).grid(
                row=index // 3, column=index % 3, sticky="ew", padx=4, pady=4
            )
        ttk.Button(vault, text="Refresh Asset Detection", command=self.refresh_selected_assets).grid(row=3, column=0, sticky="ew", pady=(4, 0))
        self.asset_paths_text = tk.Text(vault, height=10, wrap="none", state="disabled")
        self.asset_paths_text.grid(row=4, column=0, sticky="nsew", pady=(8, 0))

        links = ttk.Frame(notebook, padding=10)
        links.columnconfigure(1, weight=1)
        notebook.add(links, text="Links")
        self._link_row(links, 0, "Product URL", self.product_url_var, lambda: self.open_selected_url("product_url"))
        self._link_row(links, 1, "GitHub URL", self.github_url_var, lambda: self.open_selected_url("github_url"))
        self._link_row(links, 2, "Deployment URL", self.deployment_url_var, lambda: self.open_selected_url("deployment_url"))
        ttk.Label(links, text="Prototype path").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=(12, 8))
        ttk.Entry(links, textvariable=self.prototype_path_var).grid(row=3, column=1, sticky="ew", pady=(12, 8))
        ttk.Button(links, text="Choose", command=self.choose_prototype_path).grid(row=3, column=2, padx=(8, 0), pady=(12, 8))
        ttk.Button(links, text="Open Prototype Path", command=lambda: self.open_selected_asset("prototype_path", "prototype")).grid(row=4, column=1, columnspan=2, sticky="ew")

        notes = ttk.Frame(notebook, padding=10)
        notes.rowconfigure(0, weight=1)
        notes.columnconfigure(0, weight=1)
        notebook.add(notes, text="Notes")
        self.notes_text = tk.Text(notes, height=16, wrap="word", undo=True)
        self.notes_text.grid(row=0, column=0, sticky="nsew")
        notes_scroll = ttk.Scrollbar(notes, orient=tk.VERTICAL, command=self.notes_text.yview)
        notes_scroll.grid(row=0, column=1, sticky="ns")
        self.notes_text.configure(yscrollcommand=notes_scroll.set)

        danger_frame = ttk.Frame(detail_frame)
        danger_frame.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(danger_frame, text="Remove Missing Reference", command=self.remove_selected_reference).pack(side=tk.LEFT)

        status_bar = ttk.Frame(outer)
        status_bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        status_bar.columnconfigure(0, weight=1)
        ttk.Label(status_bar, textvariable=self.status_var, anchor="w").grid(row=0, column=0, sticky="ew")
        ttk.Button(status_bar, text="Export JSON", command=self.export_projects_json).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(status_bar, text="Export CSV", command=self.export_projects_csv).grid(row=0, column=2, padx=(8, 0))

    def _link_row(self, parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, command) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=(0, 8))
        ttk.Button(parent, text="Open", command=command).grid(row=row, column=2, padx=(8, 0), pady=(0, 8))

    def _wire_events(self) -> None:
        self.search_var.trace_add("write", lambda *_: self._load_projects())
        self.sort_var.trace_add("write", lambda *_: self._load_projects())
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", lambda _event: self.open_selected_folder())
        self.bind("<Control-r>", lambda _event: self.refresh_index())
        self.bind("<Control-f>", lambda _event: self.focus_search())
        self.bind("<Control-s>", lambda _event: self.save_details())
        self.bind("<Return>", lambda _event: self.open_selected_folder())

    def focus_search(self) -> None:
        self.search_entry.focus_set()
        self.search_entry.select_range(0, tk.END)

    def _pump_events(self) -> None:
        handled = False
        new_count = 0
        while True:
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            handled = True
            if event == "scan":
                stats = payload if isinstance(payload, dict) else {}
                new_count += int(stats.get("new", 0) or 0)
                self.status_var.set(
                    f"Index updated: {stats.get('total', 0)} projects, {stats.get('new', 0)} new, {stats.get('missing', 0)} missing"
                )
            elif event == "error":
                self.status_var.set(f"Error: {payload}")
                messagebox.showerror(__app_name__, str(payload))
        if handled:
            self._load_projects(keep_selection=True)
        if new_count:
            self.after(250, self._offer_initialize_new_projects)
        self.after(250, self._pump_events)

    def select_root_folder(self) -> None:
        initial = self.store.get_root_folder() or str(Path.home())
        folder = filedialog.askdirectory(title="Select the main folder that contains your SaaS products", initialdir=initial)
        if not folder:
            return
        self.root_var.set(folder)
        self.status_var.set("Scanning selected folder...")
        self.service.set_root_folder(folder)
        self._load_projects()

    def refresh_index(self) -> None:
        if not self.store.get_root_folder():
            messagebox.showinfo(__app_name__, "Select a main folder first.")
            return
        self.status_var.set("Refreshing index...")
        self.service.sync_in_background()

    def create_project_folder(self) -> None:
        root = self.store.get_root_folder()
        if not root:
            messagebox.showinfo(__app_name__, "Select a main folder first.")
            return
        data = self._new_project_dialog()
        if data is None:
            return
        safe_name = safe_filename(data["name"])
        if not safe_name:
            messagebox.showerror(__app_name__, "Use a valid folder name.")
            return
        folder = Path(root) / safe_name
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if data["init_vault"]:
                initialize_product_vault(folder, product_name=safe_name, brief=data["brief"], stage=data["stage"])
            else:
                readme = folder / "README.md"
                if not readme.exists():
                    readme.write_text(f"# {safe_name}\n\n{data['brief'] or 'Project notes.'}\n", encoding="utf-8")
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))
            return
        self.status_var.set(f"Created {safe_name}. Updating index...")
        self.service.sync_in_background()

    def _new_project_dialog(self) -> dict[str, object] | None:
        dialog = tk.Toplevel(self)
        dialog.title("New Product Folder")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=14)
        frame.grid(row=0, column=0, sticky="nsew")
        name_var = tk.StringVar()
        brief_var = tk.StringVar()
        stage_var = tk.StringVar(value="Idea")
        init_var = tk.BooleanVar(value=True)
        result: dict[str, object] | None = None

        ttk.Label(frame, text="Product folder name").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 8))
        name_entry = ttk.Entry(frame, textvariable=name_var, width=42)
        name_entry.grid(row=0, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(frame, text="Brief").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=(0, 8))
        ttk.Entry(frame, textvariable=brief_var, width=42).grid(row=1, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(frame, text="Stage").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=(0, 8))
        ttk.Combobox(frame, textvariable=stage_var, values=PRODUCT_STAGES, state="readonly", width=39).grid(row=2, column=1, sticky="ew", pady=(0, 8))
        ttk.Checkbutton(frame, text="Initialize Product Vault folders and starter docs", variable=init_var).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e")

        def create() -> None:
            nonlocal result
            if not name_var.get().strip():
                messagebox.showerror(__app_name__, "Enter a product folder name.", parent=dialog)
                return
            result = {"name": name_var.get(), "brief": brief_var.get(), "stage": stage_var.get(), "init_vault": init_var.get()}
            dialog.destroy()

        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(buttons, text="Create", command=create).pack(side=tk.RIGHT)
        name_entry.focus_set()
        dialog.wait_window()
        return result

    def _load_projects(self, keep_selection: bool = True) -> None:
        selected = self.selected_project_id if keep_selection else None
        projects = self.store.search_projects(self.search_var.get(), include_missing=self.show_missing_var.get())
        projects = self._sort_projects(projects)
        self.project_rows = {project.id: project for project in projects if project.id is not None}

        for item in self.tree.get_children():
            self.tree.delete(item)
        for project in projects:
            if project.id is None:
                continue
            row_tags: list[str] = []
            if project.missing:
                row_tags.append("missing")
            elif not project.vault_initialized:
                row_tags.append("unvaulted")
            name = f"{project.name} (missing)" if project.missing else project.name
            self.tree.insert(
                "",
                tk.END,
                iid=str(project.id),
                values=(
                    project.display_favorite,
                    name,
                    project.stage,
                    project.status,
                    project.display_vault,
                    project.display_tags,
                    project.display_asset_summary,
                    project.display_stack,
                    human_date(project.last_modified_at),
                    project.path,
                ),
                tags=tuple(row_tags),
            )

        if selected and str(selected) in self.tree.get_children():
            self.tree.selection_set(str(selected))
            self.tree.see(str(selected))
            self._show_details(selected)
        elif projects:
            first_id = projects[0].id
            if first_id is not None:
                self.tree.selection_set(str(first_id))
                self._show_details(first_id)
        else:
            self._clear_details()

        total = len(projects)
        root = self.store.get_root_folder()
        self.root_var.set(root or "No root folder selected")
        inbox_count = len(self.store.list_projects_needing_vault(limit=999))
        if not root:
            self.status_var.set("Select the main folder that contains your SaaS product folders.")
        elif total == 0:
            self.status_var.set("No product folders found yet. Add a folder inside the selected root to see it appear automatically.")
        elif inbox_count:
            self.status_var.set(f"Showing {total} product(s). {inbox_count} product(s) are index-only and can be initialized as Product Vaults.")
        else:
            self.status_var.set(f"Showing {total} product(s). Live watcher is active.")

    def _sort_projects(self, projects: list[ProjectRecord]) -> list[ProjectRecord]:
        mode = self.sort_var.get()
        if mode == "Recently opened":
            return sorted(projects, key=lambda p: (p.last_opened_at or "", p.name.casefold()), reverse=True)
        if mode == "Last modified":
            return sorted(projects, key=lambda p: (p.last_modified_at or "", p.name.casefold()), reverse=True)
        if mode == "Status":
            return sorted(projects, key=lambda p: (p.status.casefold(), not p.favorite, p.name.casefold()))
        if mode == "Product stage":
            return sorted(projects, key=lambda p: (p.stage.casefold(), not p.favorite, p.name.casefold()))
        if mode == "Vault status":
            return sorted(projects, key=lambda p: (not p.vault_initialized, not p.favorite, p.name.casefold()))
        if mode == "Tech stack":
            return sorted(projects, key=lambda p: (p.display_stack.casefold(), not p.favorite, p.name.casefold()))
        return sorted(projects, key=lambda p: (not p.favorite, p.name.casefold()))

    def _on_tree_select(self, _event: object | None = None) -> None:
        selection = self.tree.selection()
        if not selection:
            self._clear_details()
            return
        try:
            project_id = int(selection[0])
        except ValueError:
            return
        self._show_details(project_id)

    def _show_details(self, project_id: int) -> None:
        project = self.store.get_project(project_id)
        if not project:
            self._clear_details()
            return
        self.selected_project_id = project_id
        self._loading_details = True
        self.detail_name_var.set(project.name + (" (missing)" if project.missing else ""))
        self.detail_path_var.set(project.path)
        self.detail_meta_var.set(
            f"Status: {project.status} | Stage: {project.stage} | Stack: {project.display_stack or 'Unknown'} | "
            f"Files: {project.file_count} | Size: {human_bytes(project.folder_size_bytes)} | Modified: {human_date(project.last_modified_at)}"
        )
        self.vault_status_var.set(
            "Product Vault initialized." if project.vault_initialized else "Index-only project. Click Initialize Vault to create product docs, branding, UI/UX, prototype, marketing, and archive folders."
        )
        self.asset_summary_var.set(project.display_asset_summary or "No product vault assets detected yet.")
        self.favorite_var.set(project.favorite)
        self.status_choice_var.set(project.status if project.status in DEFAULT_STATUSES else "Active")
        self.stage_choice_var.set(project.stage if project.stage in PRODUCT_STAGES else "Idea")
        self.tags_var.set(project.display_tags)
        self.product_url_var.set(project.product_url or "")
        self.github_url_var.set(project.github_url or "")
        self.deployment_url_var.set(project.deployment_url or "")
        self.prototype_path_var.set(project.prototype_path or "")
        self.brief_text.delete("1.0", tk.END)
        self.brief_text.insert("1.0", project.brief or "")
        self.notes_text.delete("1.0", tk.END)
        self.notes_text.insert("1.0", project.notes or "")
        self._set_asset_paths(project)
        self._loading_details = False

    def _clear_details(self) -> None:
        self.selected_project_id = None
        self.detail_name_var.set("Select a project")
        self.detail_path_var.set("")
        self.detail_meta_var.set("")
        self.vault_status_var.set("")
        self.asset_summary_var.set("")
        self.favorite_var.set(False)
        self.status_choice_var.set("Active")
        self.stage_choice_var.set("Idea")
        self.tags_var.set("")
        self.product_url_var.set("")
        self.github_url_var.set("")
        self.deployment_url_var.set("")
        self.prototype_path_var.set("")
        self.brief_text.delete("1.0", tk.END)
        self.notes_text.delete("1.0", tk.END)
        self._set_asset_paths(None)

    def _set_asset_paths(self, project: ProjectRecord | None) -> None:
        rows: list[str] = []
        if project:
            for label, value in [
                ("Product brief", project.product_brief_path),
                ("Roadmap", project.roadmap_path),
                ("README", project.readme_path),
                ("Documentation", project.documentation_path),
                ("Prototype", project.prototype_path),
                ("Branding", project.branding_path),
                ("Logo", project.logo_path),
                ("Color palette", project.color_palette_path),
                ("Brand brief", project.brand_brief_path),
                ("UI/UX", project.ui_assets_path),
            ]:
                rows.append(f"{label}: {value or 'Not detected'}")
        self.asset_paths_text.configure(state="normal")
        self.asset_paths_text.delete("1.0", tk.END)
        self.asset_paths_text.insert("1.0", "\n".join(rows))
        self.asset_paths_text.configure(state="disabled")

    def selected_project(self) -> ProjectRecord | None:
        if self.selected_project_id is None:
            return None
        return self.store.get_project(self.selected_project_id)

    def save_details(self) -> None:
        if self._loading_details or self.selected_project_id is None:
            return
        brief = self.brief_text.get("1.0", tk.END).rstrip()
        notes = self.notes_text.get("1.0", tk.END).rstrip()
        self.store.update_project_user_fields(
            self.selected_project_id,
            favorite=self.favorite_var.get(),
            status=self.status_choice_var.get(),
            stage=self.stage_choice_var.get(),
            tags=self.tags_var.get(),
            notes=notes,
            brief=brief,
            product_url=self.product_url_var.get(),
            github_url=self.github_url_var.get(),
            deployment_url=self.deployment_url_var.get(),
            prototype_path=self.prototype_path_var.get(),
        )
        project = self.store.get_project(self.selected_project_id)
        if project and project.vault_initialized and self.store.get_auto_profile_sync() and not project.missing:
            try:
                save_product_profile(
                    project.path,
                    product_name=project.name,
                    brief=brief,
                    stage=self.stage_choice_var.get(),
                    status=self.status_choice_var.get(),
                    tags=split_tags(self.tags_var.get()),
                    product_url=self.product_url_var.get(),
                    github_url=self.github_url_var.get(),
                    deployment_url=self.deployment_url_var.get(),
                )
            except Exception as exc:
                self.status_var.set(f"Saved database fields, but profile file sync failed: {exc}")
                return
        self.status_var.set("Product profile saved.")
        self._load_projects(keep_selection=True)

    def toggle_favorite(self) -> None:
        project = self.selected_project()
        if not project or project.id is None:
            return
        self.store.update_project_user_fields(project.id, favorite=not project.favorite)
        self.status_var.set("Favorite updated.")
        self._load_projects(keep_selection=True)

    def initialize_selected_vault(self) -> None:
        project = self.selected_project()
        if not project or project.id is None:
            return
        if project.missing:
            messagebox.showinfo(__app_name__, "This project folder is missing from disk.")
            return
        if project.vault_initialized:
            if not messagebox.askyesno(__app_name__, "This project already has a Product Vault. Refresh/create missing starter files without overwriting existing files?"):
                return
        brief = self.brief_text.get("1.0", tk.END).rstrip() if self.selected_project_id == project.id else project.brief
        stage = self.stage_choice_var.get() if self.selected_project_id == project.id else project.stage
        try:
            assets = initialize_product_vault(project.path, product_name=project.name, brief=brief, stage=stage, overwrite=False)
            save_product_profile(
                project.path,
                product_name=project.name,
                brief=brief,
                stage=stage,
                status=self.status_choice_var.get(),
                tags=split_tags(self.tags_var.get()),
                product_url=self.product_url_var.get(),
                github_url=self.github_url_var.get(),
                deployment_url=self.deployment_url_var.get(),
            )
            self.store.update_project_asset_fields(
                project.id,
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
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))
            return
        self.status_var.set(f"Product Vault initialized for {project.name}.")
        self.service.sync_in_background()
        self._load_projects(keep_selection=True)

    def refresh_selected_assets(self) -> None:
        project = self.selected_project()
        if not project or project.id is None:
            return
        if project.missing:
            messagebox.showinfo(__app_name__, "This project folder is missing from disk.")
            return
        assets = detect_product_assets(project.path)
        self.store.update_project_asset_fields(
            project.id,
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
        self.status_var.set("Asset detection refreshed.")
        self._load_projects(keep_selection=True)

    def open_vault_inbox(self) -> None:
        projects = self.store.list_projects_needing_vault(limit=100)
        if not projects:
            messagebox.showinfo(__app_name__, "All indexed products already have Product Vault folders.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Product Vault Inbox")
        dialog.transient(self)
        dialog.grab_set()
        dialog.geometry("620x420")
        frame = ttk.Frame(dialog, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")
        dialog.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text="Index-only projects. Select products to convert into full Product Vault folders.").grid(row=0, column=0, sticky="ew", pady=(0, 8))
        listbox = tk.Listbox(frame, selectmode=tk.EXTENDED)
        listbox.grid(row=1, column=0, sticky="nsew")
        for item in projects:
            listbox.insert(tk.END, f"{item.name}  —  {item.path}")
        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, sticky="e", pady=(10, 0))

        def initialize_selected() -> None:
            indices = list(listbox.curselection())
            if not indices:
                messagebox.showinfo(__app_name__, "Select at least one product.", parent=dialog)
                return
            count = 0
            for index in indices:
                project = projects[index]
                if project.id is None:
                    continue
                assets = initialize_product_vault(project.path, product_name=project.name, brief=project.brief, stage=project.stage)
                self.store.update_project_asset_fields(
                    project.id,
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
                count += 1
            self.status_var.set(f"Initialized {count} Product Vault project(s).")
            dialog.destroy()
            self.service.sync_in_background()
            self._load_projects(keep_selection=True)

        ttk.Button(buttons, text="Close", command=dialog.destroy).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(buttons, text="Initialize Selected", command=initialize_selected).pack(side=tk.RIGHT)

    def _offer_initialize_new_projects(self) -> None:
        if self._prompting_vault:
            return
        projects = self.store.list_projects_needing_vault(limit=10, unprompted_only=True)
        if not projects:
            return
        self._prompting_vault = True
        try:
            names = "\n".join(f"- {p.name}" for p in projects[:5])
            suffix = "\n..." if len(projects) > 5 else ""
            if messagebox.askyesno(
                __app_name__,
                f"New product folder(s) detected:\n\n{names}{suffix}\n\nInitialize Product Vault folders for them now?",
            ):
                for project in projects:
                    if project.id is None:
                        continue
                    assets = initialize_product_vault(project.path, product_name=project.name, brief=project.brief, stage=project.stage)
                    self.store.update_project_asset_fields(
                        project.id,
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
                self.service.sync_in_background()
            else:
                self.store.mark_vault_prompted([p.id for p in projects if p.id is not None])
            self._load_projects(keep_selection=True)
        finally:
            self._prompting_vault = False

    def choose_prototype_path(self) -> None:
        project = self.selected_project()
        initial = project.path if project else str(Path.home())
        folder = filedialog.askdirectory(title="Choose prototype/MVP folder", initialdir=initial)
        if folder:
            self.prototype_path_var.set(normalize_path(folder))

    def open_selected_folder(self) -> None:
        self._open_selected(open_folder, "folder")

    def open_selected_vscode(self) -> None:
        self._open_selected(open_vscode, "VS Code")

    def open_selected_terminal(self) -> None:
        self._open_selected(open_terminal, "terminal")

    def open_selected_readme(self) -> None:
        self.open_selected_asset("readme_path", "README")

    def open_selected_asset(self, attr: str, label: str) -> None:
        project = self.selected_project()
        if not project:
            return
        value = getattr(project, attr, None)
        if not value:
            messagebox.showinfo(__app_name__, f"No {label} was detected for this product.")
            return
        try:
            open_path(value)
            if project.id is not None:
                self.store.mark_opened(project.id)
            self.status_var.set(f"Opened {project.name} {label}.")
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))

    def open_selected_url(self, attr: str) -> None:
        project = self.selected_project()
        if not project:
            return
        current_vars = {
            "product_url": self.product_url_var,
            "github_url": self.github_url_var,
            "deployment_url": self.deployment_url_var,
        }
        value = current_vars[attr].get() if attr in current_vars else getattr(project, attr, "")
        if not value:
            messagebox.showinfo(__app_name__, "No URL is saved yet.")
            return
        try:
            open_url(value)
            if project.id is not None:
                self.store.mark_opened(project.id)
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))

    def _open_selected(self, opener, label: str) -> None:
        project = self.selected_project()
        if not project or project.id is None:
            return
        try:
            opener(project.path)
            self.store.mark_opened(project.id)
            self.status_var.set(f"Opened {project.name} in {label}.")
            self._load_projects(keep_selection=True)
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))

    def remove_selected_reference(self) -> None:
        project = self.selected_project()
        if not project or project.id is None:
            return
        if not project.missing:
            messagebox.showinfo(__app_name__, "This button only removes references for folders that are missing from disk.")
            return
        if not messagebox.askyesno(__app_name__, f"Remove the missing index reference for {project.name}?"):
            return
        self.store.delete_project_reference(project.id)
        self.selected_project_id = None
        self._load_projects(keep_selection=False)

    def export_projects_json(self) -> None:
        self._export_projects("json")

    def export_projects_csv(self) -> None:
        self._export_projects("csv")

    def _export_projects(self, kind: str) -> None:
        projects = self.store.list_projects(include_missing=self.show_missing_var.get())
        default_name = f"saas-product-vault-index-{datetime.now().strftime('%Y%m%d-%H%M%S')}.{kind}"
        path = filedialog.asksaveasfilename(
            title=f"Export {kind.upper()}",
            initialfile=default_name,
            defaultextension=f".{kind}",
            filetypes=[(kind.upper(), f"*.{kind}"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            if kind == "json":
                export_json(projects, path)
            else:
                export_csv(projects, path)
            self.status_var.set(f"Exported {len(projects)} product(s) to {path}")
        except Exception as exc:
            messagebox.showerror(__app_name__, str(exc))

    def open_settings_dialog(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Settings")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=14)
        frame.grid(row=0, column=0, sticky="nsew")

        depth_var = tk.IntVar(value=self.store.get_scan_depth())
        interval_var = tk.DoubleVar(value=self.store.get_poll_interval())
        sync_var = tk.BooleanVar(value=self.store.get_auto_profile_sync())

        ttk.Label(frame, text="Scan depth").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 8))
        ttk.Spinbox(frame, from_=1, to=5, textvariable=depth_var, width=8).grid(row=0, column=1, sticky="w", pady=(0, 8))
        ttk.Label(frame, text="1 = direct subfolders. Higher values include organization folders.").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Label(frame, text="Auto-refresh interval seconds").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=(0, 8))
        ttk.Spinbox(frame, from_=0.5, to=60.0, increment=0.5, textvariable=interval_var, width=8).grid(row=2, column=1, sticky="w", pady=(0, 8))
        ttk.Checkbutton(frame, text="Sync saved profile fields to 01_Product/product-profile.json", variable=sync_var).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))

        def save() -> None:
            try:
                self.store.set_scan_depth(int(depth_var.get()))
                self.store.set_poll_interval(float(interval_var.get()))
                self.store.set_auto_profile_sync(bool(sync_var.get()))
            except Exception as exc:
                messagebox.showerror(__app_name__, str(exc))
                return
            self.service.restart_watcher()
            self.refresh_index()
            dialog.destroy()

        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(buttons, text="Save", command=save).pack(side=tk.RIGHT)
        dialog.wait_visibility()
        dialog.focus_set()

    def show_about(self) -> None:
        messagebox.showinfo(
            __app_name__,
            f"{__app_name__} {__version__}\n\n"
            "A local SaaS/Product Vault command center that indexes product folders, watches for new folders, "
            "creates structured product documentation folders, and tracks prototypes, docs, branding, UI assets, briefs, links, and launch stages.",
        )

    @staticmethod
    def _sanitize_folder_name(name: str) -> str:
        return safe_filename(name)

    def _on_close(self) -> None:
        try:
            self.service.stop_watcher()
            self.store.close()
        finally:
            self.destroy()


def run_app(db_path: str | Path | None = None) -> None:
    app = ProjectIndexerApp(db_path=db_path)
    app.mainloop()
