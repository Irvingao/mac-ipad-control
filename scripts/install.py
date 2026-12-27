#!/usr/bin/python3
"""Install a local release and a Codex skill. Dry run by default. No network."""

import argparse
import datetime
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(PROJECT / "scripts"))
from bootstrap import release_id, verify_release  # noqa: E402

from ipad_control import channel as ch  # noqa: E402
from ipad_control.channel import Stop, require  # noqa: E402
from ipad_control.tablet import exclusive  # noqa: E402

BASE = ch.BASE
CODEX = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser().absolute()
SKILL = "mac-ipad-control"
SKILL_FILES = ("SKILL.md", "agents/openai.yaml", "scripts/quick.py", "references/wechat.md")
APP = ch.APP
ORIGINAL = Path("/Applications/iPad & iPhone Use.app")


def verify_app(app):
    require(app.is_dir() and not app.is_symlink(), "Expected a local macOS app.")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    require(
        info["CFBundleIdentifier"] == "local.codex.ipadcontrol"
        and info.get("CFBundleShortVersionString") == "0.1.0"
        and str(info["CFBundleVersion"]) == "6",
        "Expected the local beta 6 variant.",
    )
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def install_app(apply):
    source = PROJECT / "build" / APP.name
    if APP.exists():
        verify_app(APP)
        print("Keeping the existing compatible app and its privacy grants.")
        return
    verify_app(source)
    print("Install the locally signed app in ~/Applications. Keep the original app.")
    if not apply:
        return
    APP.parent.mkdir(exist_ok=True, mode=0o700)
    require(ch.owned(APP.parent, True), "Unsafe destination directory.")
    with tempfile.TemporaryDirectory(dir=APP.parent) as td:
        staged = Path(td) / APP.name
        shutil.copytree(source, staged, symlinks=True, copy_function=shutil.copy)
        verify_app(staged)
        require(not APP.exists() and not APP.is_symlink(), "Destination changed.")
        staged.rename(APP)
    BASE.mkdir(parents=True, exist_ok=True, mode=0o700)


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def contents(path):
    if not path.exists() and not path.is_symlink():
        return None
    require(ch.owned(path) and path.stat().st_nlink == 1, "Unsafe destination file.")
    return path.read_bytes()


def safe_parent(path, create=False):
    require(path.is_absolute() and ".." not in path.parts, "Invalid installation path.")
    root = next((p for p in (BASE, CODEX) if p in path.parents), None)
    require(root is not None, "Destination outside local installation.")
    for i in range(len(path.relative_to(root).parts)):
        directory = root.joinpath(*path.relative_to(root).parts[:i])
        require(not directory.is_symlink(), "Symbolic link in installation path.")
        if not directory.exists():
            if not create:
                return
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(ch.owned(directory, True), "Unsafe installation directory.")


def atomic(path, before, after):
    safe_parent(path, True)
    require(contents(path) == before, "A local file changed. Review it before trying again.")
    if after is None:
        if before is not None:
            path.unlink()
        return
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            out.write(after)
            out.flush()
            os.fsync(out.fileno())
        require(contents(path) == before, "A local file changed during installation.")
        os.replace(temp, path)
    finally:
        if temp and temp.exists():
            temp.unlink()


def targets():
    return {
        "binding": BASE / "binding.json",
        "bootstrap": BASE / "ipad_control.py",
        "release": BASE / "active-release",
        "config": CODEX / "config.toml",
        **{"skill/" + p: CODEX / "skills" / SKILL / p for p in SKILL_FILES},
    }


def changes(files):
    result = []
    for key, after in files.items():
        path = targets()[key]
        safe_parent(path)
        old = contents(path)
        if old != after:
            result.append((key, old, after))
    return result


def commit(rows):
    if not rows:
        return None
    name = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    folder = BASE / "backup" / name
    safe_parent(folder / "snapshot.json", True)
    listing = []
    for i, (key, prior, new) in enumerate(rows):
        listing.append(dict(target=key, old=digest(prior), new=digest(new)))
        if prior is not None:
            with (folder / str(i)).open("xb") as f:
                f.write(prior)
    with (folder / "snapshot.json").open("x", encoding="utf-8") as f:
        json.dump({"project": SKILL, "files": listing}, f)
    done = []
    try:
        for key, old, new in rows:
            path = targets()[key]
            atomic(path, old, new)
            done.append((path, old, new))
    except BaseException:
        for path, old, new in reversed(done):
            atomic(path, new, old)
        raise
    return name


def restore(snapshot):
    require(re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", snapshot), "Invalid snapshot name.")
    folder = BASE / "backup" / snapshot
    safe_parent(folder / "snapshot.json")
    meta = ch.private_json(folder / "snapshot.json")
    require(meta["project"] == SKILL, "Unknown snapshot.")
    plan = {}
    for idx, r in reversed(list(enumerate(meta["files"]))):
        key = r["target"]
        path = targets()[key]
        safe_parent(path)
        require(
            digest(contents(path)) == r["new"], "A target changed since install. Nothing restored."
        )
        old = contents(folder / str(idx)) if r["old"] is not None else None
        require(digest(old) == r["old"] and key not in plan, "Snapshot is incomplete.")
        plan[key] = old
    return plan


def release_files():
    folder = SRC / "ipad_control"
    files = {
        f.name: f.read_bytes()
        for f in sorted(folder.glob("*.py"))
        if f.is_file() and not f.is_symlink()
    }
    require("__init__.py" in files and "server.py" in files, "Missing package source.")
    lib = folder / "pixels.dylib"
    require(lib.is_file() and not lib.is_symlink(), "Run make pixels first.")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(lib)], check=True)
    files[lib.name] = lib.read_bytes()
    return release_id(files), files


def stage_release(key, files):
    target = BASE / "releases" / key
    safe_parent(target / "ipad_control", True)
    package = target / "ipad_control"
    if package.exists():
        require(
            ch.owned(package, True)
            and {p.name for p in package.iterdir()} == set(files)
            and all(contents(package / k) == v for k, v in files.items()),
            "Existing release differs from source.",
        )
        return
    with tempfile.TemporaryDirectory(dir=target) as td:
        tmp = Path(td) / "ipad_control"
        tmp.mkdir(mode=0o700)
        for name, data in files.items():
            (tmp / name).write_bytes(data)
        subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", str(tmp / "pixels.dylib")], check=True
        )
        tmp.rename(package)


def skill_files():
    source = PROJECT / "skills" / SKILL
    return {"skill/" + name: (source / name).read_bytes() for name in SKILL_FILES}


def runtime_files(key, adopt=False):
    verify_app(APP)
    registered = ch.registration()
    if (BASE / "binding.json").exists():
        require(ch.binding() == registered, "Existing binding differs.")
    identity = (
        json.dumps(dict(version=1, id=registered.id, name=registered.name), ensure_ascii=False)
        + "\n"
    )
    source = (PROJECT / "scripts/bootstrap.py").read_bytes()
    existing = contents(BASE / "ipad_control.py")
    if (
        existing is not None
        and existing != source
        and b"mac-ipad-control launcher." not in existing
    ):
        require(
            adopt and b"Local MCP server." in existing and b"class Latest:" in existing,
            "Previous launcher detected. Review and use --adopt-legacy only for a compatible local beta.",
        )
    return {"binding": identity.encode(), "bootstrap": source, "release": (key + "\n").encode()}


def codex_config(data, migrate_wechat=False):
    """Handle canonical local stdio sections. Refuse unrecognized layouts and duplicates."""
    cfg = (data or b"").decode("utf-8")
    require(
        "\r" not in cfg and "'" * 3 not in cfg and '"' * 3 not in cfg,
        "Nonstandard TOML, configure the two MCP entries manually.",
    )
    # A dotted key or inline table can already define one of our servers without a
    # literal section header. Avoid appending a conflicting table on Python 3.9.
    names = {"deviceuse", "ipad_control"}
    if migrate_wechat:
        names.add("ipad_wechat")
    section = ""
    seen = set()
    for line in cfg.splitlines():
        code = line.split("#", 1)[0].strip()
        if code.startswith("["):
            section = re.sub(r"""[\s'"]""", "", code.strip("[]"))
            if section in {"mcp_servers." + name for name in names}:
                require(
                    line.rstrip() == "[" + section + "]" and section not in seen,
                    "Nonstandard or duplicate MCP header. No entries changed.",
                )
                seen.add(section)
        elif "=" in code:
            key = re.sub(r"""[\s'"]""", "", code.split("=", 1)[0])
            if not section:
                require(
                    key != "mcp_servers"
                    and not (key.startswith("mcp_servers.") and key.split(".")[1] in names),
                    "Inline MCP configuration. No entries changed.",
                )
            if section == "mcp_servers":
                require(
                    key.split(".")[0] not in names, "Nonstandard MCP entry. No entries changed."
                )

    def quoted(path):
        return json.dumps(str(path), ensure_ascii=False)

    for name, cmd, argv in (
        ("deviceuse", APP / "Contents/MacOS/deviceuse", ["mcp"]),
        ("ipad_control", Path("/usr/bin/python3"), ["-I", "-B", str(BASE / "ipad_control.py")]),
    ):
        head = f"[mcp_servers.{name}]"
        command = "command = " + quoted(cmd)
        args = "args = " + json.dumps(argv, ensure_ascii=False)
        match = list(re.finditer(r"(?m)^" + re.escape(head) + r"[ \t]*$", cfg))
        if not match:
            require(
                not re.search(r"(?m)^\s*\[[^\n]*\b" + name + r"\b", cfg),
                "Nonstandard MCP layout. No entries changed.",
            )
            cfg += (
                ("" if not cfg else "\n" if cfg.endswith("\n") else "\n\n")
                + head
                + "\n"
                + command
                + "\n"
                + args
                + "\n"
            )
            continue
        require(len(match) == 1, "Duplicate server entry.")
        start = match[0].end()
        following = re.search(r"\n[ \t]*\[", cfg[start:])
        end = start + following.start() if following else len(cfg)
        block = cfg[start:end]
        if name == "deviceuse":
            old = "command = " + quoted(ORIGINAL / "Contents/MacOS/deviceuse")
            block = "\n".join(command if line == old else line for line in block.split("\n"))
        require(
            block.splitlines().count(command) == 1 and block.splitlines().count(args) == 1,
            "A different MCP entry already exists. Refusing to overwrite it.",
        )
        cfg = cfg[:start] + block + cfg[end:]
    if migrate_wechat:
        header = '[mcp_servers.ipad_wechat]\ncommand = "/usr/bin/python3"\nargs = '
        old = header + json.dumps(
            ["-I", "-B", str(ch.LEGACY / "ipad_wechat.py")], ensure_ascii=False
        )
        new = header + json.dumps(
            ["-I", "-B", str(BASE / "ipad_control.py"), "--wechat-only"], ensure_ascii=False
        )
        require(
            cfg.count(header) == 1
            and any(re.search("(?m)^" + re.escape(section) + "$", cfg) for section in (old, new)),
            "Unrecognized legacy entry. Nothing changed.",
        )
        cfg = cfg.replace(old, new)
    return cfg.encode()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("app", "install", "skill", "configure", "restore"))
    parser.add_argument("--apply", action="store_true", help="Change this user's installation.")
    parser.add_argument("--snapshot", default="")
    parser.add_argument("--adopt-legacy", action="store_true")
    parser.add_argument("--migrate-wechat", action="store_true")
    args = parser.parse_args()
    if args.action == "app":
        install_app(args.apply)
        return
    stage = None
    if args.action == "install":
        key, files = release_files()
        stage = key, files
        plan = {**skill_files(), **runtime_files(key, args.adopt_legacy)}
    elif args.action == "skill":
        plan = skill_files()
    elif args.action == "configure":
        verify_app(APP)
        ch.binding()
        require(
            (BASE / "active-release").is_file() and (BASE / "ipad_control.py").is_file(),
            "Install first.",
        )
        plan = {"config": codex_config(contents(CODEX / "config.toml"), args.migrate_wechat)}
    else:
        plan = restore(args.snapshot)
    rows = changes(plan)
    if not rows:
        if stage:
            package = BASE / "releases" / stage[0] / "ipad_control"
            safe_parent(package / "server.py")
            verify_release(package, stage[0])
        print("Already up to date.")
        return
    for key, _, _ in rows:
        print("Update", key)
    if not args.apply:
        print("Dry run. No files changed.")
        return
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(ch.owned(BASE, True), "Local support directory is not trusted.")
    with exclusive(BASE / "install.lock"), exclusive(BASE / "control.lock"):
        require(rows == changes(plan), "Files changed after preview.")
        if stage:
            stage_release(*stage)
        snapshot = commit(rows)
    print("Restore with scripts/install.py restore --snapshot", snapshot, "--apply")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, Stop, subprocess.CalledProcessError, KeyError) as e:
        raise SystemExit(str(e)) from None
