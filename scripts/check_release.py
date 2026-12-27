"""Check actual Git index objects. Print file names only, never private matches."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_ROOT = {
    "README.md",
    "README.en.md",
    "CHANGELOG.md",
    "LICENSE",
    "NOTICE",
    "Makefile",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "pyproject.toml",
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
}
ALLOWED_PREFIX = (
    "native/",
    "src/ipad_control/",
    "scripts/",
    "tests/",
    "docs/",
    "skills/mac-ipad-control/",
    ".github/",
)
ALLOWED_SUFFIX = {".md", ".swift", ".c", ".py", ".sh", ".yaml", ".yml"}
PATTERNS = [
    rb"(?i)(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{20,}",
    rb"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----",
    rb"(?i)https?://[^\s/]+:[^\s/]+@",
    rb"(?i)(?:^|\s)(?:GH_TOKEN|GITHUB_TOKEN|api_key|oauth_token)\s*[:=]\s*['\"]?[A-Za-z0-9_-]{12,}",
    rb"(?i)(?:[A-Za-z]:\\Users\\[^\\\s]+|/Users/[A-Za-z0-9_.-]+/|/private/var/folders/[a-z0-9_]{2}/)",
    rb"(?i)\b(?:TARGET|USB_ID|DEVICE_ID)\s*=\s*['\"][0-9a-f]{20,}['\"]",
]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def safe_source(name, data):
    path = Path(name)
    if name not in ALLOWED_ROOT and not (
        name.startswith(ALLOWED_PREFIX) and path.suffix in ALLOWED_SUFFIX
    ):
        return False
    if len(data) > 500000 or b"\x00" in data or ".." in path.parts or path.is_absolute():
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not any(re.search(pattern, data) for pattern in PATTERNS)


def main():
    entries = git("ls-files", "--stage", "-z").split(b"\x00")
    tracked = set()
    problems = []
    for item in entries:
        if not item:
            continue
        head, path = item.split(b"\t", 1)
        mode, oid, stage = head.decode().split()
        name = path.decode("utf-8")
        tracked.add(name)
        if (
            mode not in {"100644", "100755"}
            or stage != "0"
            or not safe_source(name, git("cat-file", "blob", oid))
        ):
            problems.append(name)
    required = {
        "README.md",
        "LICENSE",
        "Makefile",
        "SECURITY.md",
        "src/ipad_control/server.py",
        "skills/mac-ipad-control/SKILL.md",
        "scripts/install.py",
        "native/pixels.c",
    }
    problems.extend(sorted(required - tracked))
    if problems:
        raise SystemExit("Review these files before publishing:\n" + "\n".join(problems))
    print(f"Checked {len(tracked)} indexed UTF-8 source files. No blocked paths or patterns.")


if __name__ == "__main__":
    main()
