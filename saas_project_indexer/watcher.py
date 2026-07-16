from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .models import DetectedProject
from .scanner import ProjectScanner, ScanOptions
from .storage import SQLiteStore

ScanCallback = Callable[[dict[str, int]], None]
ErrorCallback = Callable[[Exception], None]


class PollingFolderWatcher:
    """Simple dependency-free watcher that detects new/removed project folders."""

    def __init__(self, scanner_factory: Callable[[], ProjectScanner], on_change: Callable[[], None], interval: float = 2.0):
        self.scanner_factory = scanner_factory
        self.on_change = on_change
        self.interval = max(0.5, interval)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_signature: tuple[tuple[str, float], ...] | None = None

    def start(self) -> None:
        self.stop()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="project-indexer-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._stop_event.set()
            self._thread.join(timeout=2.0)
        self._thread = None

    def _run(self) -> None:
        scanner = self.scanner_factory()
        self._last_signature = scanner.root_signature()
        while not self._stop_event.wait(self.interval):
            scanner = self.scanner_factory()
            signature = scanner.root_signature()
            if signature != self._last_signature:
                self._last_signature = signature
                self.on_change()


@dataclass(slots=True)
class SyncResult:
    total: int
    new: int
    updated: int
    missing: int


class ProjectIndexService:
    def __init__(
        self,
        store: SQLiteStore,
        on_scan: ScanCallback | None = None,
        on_error: ErrorCallback | None = None,
    ):
        self.store = store
        self.on_scan = on_scan
        self.on_error = on_error
        self._watcher: PollingFolderWatcher | None = None
        self._sync_lock = threading.Lock()

    def get_root_folder(self) -> str | None:
        return self.store.get_root_folder()

    def set_root_folder(self, folder: str | Path) -> SyncResult:
        self.store.set_root_folder(folder)
        result = self.sync_now()
        self.restart_watcher()
        return result

    def scanner(self) -> ProjectScanner:
        root = self.store.get_root_folder() or ""
        return ProjectScanner(
            ScanOptions(
                root_folder=root,
                depth=self.store.get_scan_depth(),
                include_hidden=False,
                read_git=True,
            )
        )

    def sync_now(self) -> SyncResult:
        with self._sync_lock:
            root = self.store.get_root_folder()
            if not root:
                return SyncResult(total=0, new=0, updated=0, missing=0)
            detected: list[DetectedProject] = self.scanner().scan()
            new, updated, missing = self.store.upsert_detected_projects(detected, root_folder=root)
            result = SyncResult(total=len(detected), new=new, updated=updated, missing=missing)
        if self.on_scan:
            self.on_scan({"total": result.total, "new": result.new, "updated": result.updated, "missing": result.missing})
        return result

    def sync_in_background(self) -> None:
        def worker() -> None:
            try:
                self.sync_now()
            except Exception as exc:  # pragma: no cover - defensive UI path
                if self.on_error:
                    self.on_error(exc)

        threading.Thread(target=worker, name="project-indexer-sync", daemon=True).start()

    def restart_watcher(self) -> None:
        self.stop_watcher()
        root = self.store.get_root_folder()
        if not root:
            return
        if not Path(root).exists():
            return
        self._watcher = PollingFolderWatcher(
            scanner_factory=self.scanner,
            on_change=self.sync_in_background,
            interval=self.store.get_poll_interval(),
        )
        self._watcher.start()

    def stop_watcher(self) -> None:
        if self._watcher:
            self._watcher.stop()
            self._watcher = None
