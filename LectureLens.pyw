"""Double-click to use the project's Python environment without a console."""

import ctypes
from pathlib import Path
import subprocess


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    try:
        subprocess.Popen([root / ".venv/Scripts/pythonw.exe", "-m", "app.desktop"], cwd=root)
    except OSError:
        ctypes.windll.user32.MessageBoxW(0, "Set up .venv first. See README.md.", "LectureLens", 16)
