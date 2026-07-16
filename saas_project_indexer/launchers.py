from __future__ import annotations

import os
import platform
import shlex
import shutil
import subprocess
import webbrowser
from pathlib import Path


def _run(args: list[str], *, cwd: str | Path | None = None) -> None:
    subprocess.Popen(args, cwd=str(cwd) if cwd else None, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_path(path: str | Path) -> None:
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")
    system = platform.system()
    if system == "Windows":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif system == "Darwin":
        _run(["open", str(target)])
    else:
        opener = shutil.which("xdg-open") or shutil.which("gio")
        if opener and Path(opener).name == "gio":
            _run([opener, "open", str(target)])
        elif opener:
            _run([opener, str(target)])
        else:
            raise RuntimeError("No system file opener found. Install xdg-open or open the path manually.")


def open_folder(path: str | Path) -> None:
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f"Folder not found: {folder}")
    open_path(folder)


def open_vscode(path: str | Path) -> None:
    folder = Path(path).expanduser().resolve()
    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")
    code = shutil.which("code") or shutil.which("code-insiders")
    if not code:
        raise RuntimeError("VS Code command-line launcher was not found. Install the 'code' command from VS Code.")
    _run([code, str(folder)])


def open_terminal(path: str | Path) -> None:
    folder = Path(path).expanduser().resolve()
    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")
    system = platform.system()
    if system == "Windows":
        wt = shutil.which("wt")
        if wt:
            _run([wt, "-d", str(folder)])
        else:
            subprocess.Popen(["cmd", "/K", f"cd /d {str(folder)}"])
    elif system == "Darwin":
        script = f'tell application "Terminal" to do script "cd {shlex.quote(str(folder))}"'
        _run(["osascript", "-e", script])
    else:
        terminal_candidates = [
            "x-terminal-emulator",
            "gnome-terminal",
            "konsole",
            "xfce4-terminal",
            "mate-terminal",
            "lxterminal",
            "alacritty",
            "kitty",
        ]
        for name in terminal_candidates:
            exe = shutil.which(name)
            if not exe:
                continue
            if name == "gnome-terminal":
                _run([exe, "--working-directory", str(folder)])
            elif name == "konsole":
                _run([exe, "--workdir", str(folder)])
            elif name in {"alacritty", "kitty"}:
                _run([exe, "--working-directory", str(folder)])
            else:
                _run([exe], cwd=folder)
            return
        raise RuntimeError("No terminal application was found on this system.")


def open_url(url: str) -> None:
    target = (url or "").strip()
    if not target:
        raise ValueError("No URL provided.")
    if not (target.startswith("http://") or target.startswith("https://")):
        target = "https://" + target
    if not webbrowser.open(target):
        raise RuntimeError(f"Could not open URL: {target}")
