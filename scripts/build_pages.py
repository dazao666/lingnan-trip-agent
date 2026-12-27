"""Build the zero-server GitHub Pages edition under docs/.

The generated site runs the same Python agent in the visitor's browser through
Pyodide. Only public source/data files are copied; no credentials are included.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    DOCS.mkdir(exist_ok=True)
    for name in ("index.html", "styles.css", "app.js", "static-bootstrap.js", "favicon.svg"):
        shutil.copy2(ROOT / "web" / name, DOCS / name)
    for folder, pattern in (("agent", "*.py"), ("data", "*.json")):
        target = DOCS / folder
        target.mkdir(exist_ok=True)
        for source in sorted((ROOT / folder).glob(pattern)):
            if source.name == "llm.py":
                continue
            shutil.copy2(source, target / source.name)
    print("GitHub Pages 静态版已生成到 docs/：")
    print("  前端：index.html / styles.css / app.js / static-bootstrap.js / favicon.svg")
    print("  运行时：agent 源码 + data 八城资料，由 Pyodide 在浏览器内执行")


if __name__ == "__main__":
    main()
