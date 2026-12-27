"""Build a separate MIT-licensed local variant from the unmodified beta 6 sources."""

import argparse
import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parents[1] / "native"
parser = argparse.ArgumentParser(
    description="Prepare an isolated, locally signed side-by-side app."
)
parser.add_argument("--out", type=Path, default=here.parent / "build")
args = parser.parse_args()
if not os.uname().machine == "arm64" or not os.uname().sysname == "Darwin":
    raise RuntimeError("Apple Silicon and macOS are required.")
os.umask(0o077)
args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
base = args.out.resolve()
official = Path("/Applications/iPad & iPhone Use.app")
scratch = tempfile.TemporaryDirectory(prefix="source-", dir=base)
source = Path(scratch.name) / "upstream"
dest = base / "iPad Control for Codex.app"
bid = "local.codex.ipadcontrol"
original = "io.github.qianfengxy.ipad-iphone-use"
commit = "73e7ca2e92d50e629fb76f95324e0e2a8b386191"


def run(*cmd, cwd=base):
    subprocess.run(list(map(str, cmd)), cwd=cwd, check=True)


def patch(path, a, b):
    s = path.read_text()
    if s.count(a) != 1:
        raise RuntimeError("Source changed: " + str(path))
    path.write_text(s.replace(a, b))


if dest.exists():
    raise FileExistsError(dest)
run(
    "/usr/bin/git",
    "-c",
    "credential.helper=",
    "-c",
    "advice.detachedHead=false",
    "clone",
    "--depth",
    "1",
    "--single-branch",
    "--branch",
    "v0.1.0-beta.6",
    "https://github.com/qianfengXY/ipad-iphone-use.git",
    source,
)
if (
    subprocess.check_output(
        ["/usr/bin/git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    != commit
):
    raise RuntimeError("wrong version")
run("/usr/bin/git", "diff", "--exit-code", "HEAD", cwd=source)
run("/usr/bin/codesign", "--verify", "--deep", "--strict", official)
info = plistlib.loads((official / "Contents/Info.plist").read_bytes())
if (
    info["CFBundleIdentifier"] != original
    or str(info["CFBundleVersion"]) != "6"
    or info["CFBundleShortVersionString"] != "0.1.0"
):
    raise RuntimeError("wrong installed app version")
for file in ["app_runtime.py", "mcp_server.py", "client_setup.py", "textinput.py", "cli.py"]:
    if (source / "Sources/Client" / file).read_bytes() != (
        official / "Contents/Resources/Client" / ("deviceuse" if file == "cli.py" else file)
    ).read_bytes():
        raise RuntimeError(file)
if dest.exists():
    raise FileExistsError(dest)
final = dest
dest = source.parent / final.name
shutil.copytree(official, dest, symlinks=True, copy_function=shutil.copy)
d = dest / "Contents"
src = source.parent / "local-src"
shutil.copytree(source / "Sources", src)
for item in src.rglob("*"):
    if item.is_symlink():
        raise RuntimeError("unexpected source symlink")
info.update(
    CFBundleIdentifier=bid,
    CFBundleName="iPad Control for Codex",
    CFBundleDisplayName="iPad Control for Codex",
    CFBundleURLTypes=[dict(CFBundleURLName=bid, CFBundleURLSchemes=[bid])],
)
(d / "Info.plist").write_bytes(plistlib.dumps(info))
# Keep the same registry and service lock as upstream, so a second publisher cannot start.
patch(
    src / "App/AppInstallation.swift",
    "support:appSupport.appendingPathComponent(id,isDirectory:true)",
    'support:appSupport.appendingPathComponent("' + original + '",isDirectory:true)',
)
patch(
    d / "Resources/Client/app_runtime.py",
    '"Library/Application Support" / identifier',
    '"Library/Application Support" / "' + original + '"',
)
main = src / "App/main.swift"
patch(
    main,
    "let delegate = MainMenu(installation:installation)",
    'let delegate:NSApplicationDelegate = CommandLine.arguments.contains("--request-local-permissions") ? LocalPermission() : MainMenu(installation:installation)',
)
menu = src / "App/MainMenu.swift"
menu.write_text(menu.read_text().replace("iPad & iPhone Use", "iPad Control for Codex"))
p = src / "Input/HIDInputWorker.swift"
patch(
    p,
    "    private let actions = NSLock()",
    """    private let actions = NSLock()
    private let pointerEpoch = UUID().uuidString
    private let initialPeer = try? HostBinding.read(AppPaths.run.appendingPathComponent("peer.json"))""",
)
patch(
    p,
    'if op == "status" { return DispatchQueue.main.sync { transport.inputStatus } }',
    """if op == "status" {
                var s=DispatchQueue.main.sync { transport.inputStatus }
                s["codexPointerVersion"]=1
                s["codexPointerEpoch"]=pointerEpoch
                return s
            }""",
)
patch(
    p,
    "return try actions.withLock {",
    """return try actions.withLock {
                if op == "codex_pointer" { return try pointerAction(args) }""",
)
p.write_text(p.read_text() + (here / "PointerExtension.swift").read_text())
# Preserve the upstream capture, writer, framework and CLI binaries. Do not change the OS build checks.
cache = base / "cache"
cache.mkdir(exist_ok=True)


def compile_to(binaries, out, extra=()):
    files = []
    for pat in binaries.split():
        matches = sorted(src.glob(pat))
        if not matches:
            raise RuntimeError(pat)
        files += matches
    run(
        "/usr/bin/swiftc",
        "-target",
        "arm64-apple-macosx26.0",
        "-module-cache-path",
        cache,
        "-file-prefix-map",
        str(base) + "=.",
        *files,
        *extra,
        "-o",
        out,
    )


def sign(name, ident):
    run(
        "/usr/bin/codesign",
        "--force",
        "--sign",
        "-",
        "--identifier",
        ident,
        "--timestamp=none",
        name,
    )


pub = d / "Helpers/publisher"
pub.unlink()
compile_to(
    "Shared/*.swift Publisher/*.swift Input/*.swift Daemon/DeviceRegistry.swift Daemon/DeviceProfile.swift Daemon/LocalServer.swift Daemon/InputBackend.swift Daemon/RuntimeSettings.swift",
    pub,
)
sign(pub, bid + ".publisher")
exe = d / "MacOS/DeviceUseApp"
exe.unlink()
compile_to(
    "Shared/ControlClient.swift Screen/ScreenDiscovery.swift Mac/MacControlSettings.swift App/*.swift Input/ClassicHIDDescriptor.swift Daemon/PhoneNotificationCenter.swift Preview/*.swift",
    exe,
    [
        here / "LocalPermission.swift",
        "-framework",
        "ServiceManagement",
        "-framework",
        "IOBluetooth",
        "-framework",
        "AppKit",
        "-framework",
        "AVFoundation",
        "-framework",
        "CoreBluetooth",
    ],
)
sign(dest, bid)
run("/usr/bin/codesign", "--verify", "--deep", "--strict", "--verbose", dest)
dest.rename(final)
scratch.cleanup()
print("Verified build", final)
