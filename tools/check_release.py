"""Local release-content screening; not a replacement for a full secret review."""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", ".venv", "__pycache__", "build", "dist", "dist-test",
              "review-output", "simulation-output"}
FORBIDDEN_SUFFIXES = {".schdoc", ".prjpcb", ".schlib", ".intlib", ".pcbdoc", ".pcblib",
                      ".exe", ".dll", ".zip", ".7z", ".pyc"}
PRIVATE_TOKENS = ["A" + "SUS", "MOT" + "RO", "hydro" + "cean", "D:\\" + "Kimi", "D:/" + "Kimi",
                  "C:\\Users\\" + "A" + "SUS", "C:/Users/" + "A" + "SUS"]
SECRET_PATTERNS = [r"ghp_[A-Za-z0-9]{30,}", r"github_pat_[A-Za-z0-9_]{30,}",
                   r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
                   r"(?i)(?:api[_-]?key|secret|token)\s*[:=]\s*['\"][^'\"]{16,}"]


def main() -> int:
    failures = []
    files = [path for path in ROOT.rglob("*") if path.is_file()
             and not any(part in SKIP_PARTS for part in path.relative_to(ROOT).parts)]
    for path in files:
        relative = path.relative_to(ROOT)
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            failures.append(f"forbidden binary/project artifact: {relative}")
        if path.stat().st_size > 3_000_000:
            failures.append(f"oversized file needs review: {relative}")
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="latin-1")
        except OSError as exc:
            failures.append(f"cannot read {relative}: {exc}")
            continue
        for token in PRIVATE_TOKENS:
            if token.casefold() in text.casefold():
                failures.append(f"private/local identifier {token!r}: {relative}")
        for pattern in SECRET_PATTERNS:
            if re.search(pattern, text):
                failures.append(f"possible secret pattern: {relative}")
    license_path = ROOT / "LICENSE"
    if not license_path.is_file() or license_path.stat().st_size < 30000:
        failures.append("LICENSE is missing or incomplete")
    for required in ("README.md", "README.zh-CN.md", "NOTICE", "pyproject.toml"):
        if not (ROOT / required).is_file():
            failures.append(f"missing {required}")
    print(f"Screened {len(files)} files, {sum(path.stat().st_size for path in files)} bytes")
    if failures:
        print("\n".join(f"FAIL: {item}" for item in failures))
        return 1
    print("Release-content screening passed; manually review the staged diff as well.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
