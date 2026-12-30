#!/usr/bin/env python3

import argparse
import contextlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

HERE = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent / "app"
sys.path.insert(0, str(HERE))
import cli_ai  # noqa: E402
from names import cloud_folder  # noqa: E402
from version import VERSION  # noqa: E402

_lock = None


class CantUse(ValueError):
    pass


def stop(text):
    if _lock:
        _lock.close()
    print(text)
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        ask("Press Enter to close. ")
    sys.exit(1)


def ask(text):
    try:
        return input(text).strip()
    except EOFError:
        return ""


def config_dir():
    if os.environ.get("CONFIG_DIR"):
        return Path(os.environ["CONFIG_DIR"]).resolve()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "NAS Tidy"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/NAS Tidy"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nas-tidy"


def _within(p, parent):
    return p == parent or parent in p.parents


def is_cloud(folder):
    return bool(
        cloud_folder(str(folder))
        and not (sys.platform == "win32" and re.match(r".:", str(folder)))
        and not os.path.exists(folder)
    )


def system_folders():
    if sys.platform == "win32":
        names = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")]
    else:
        names = [
            "/bin",
            "/boot",
            "/dev",
            "/etc",
            "/lib",
            "/proc",
            "/sbin",
            "/sys",
            "/usr",
            "/System",
            "/Library",
            "/Applications",
        ]
    return [Path(os.path.realpath(n)) for n in names if n]


def check_folders(folders):
    out, clouds = [], [f for f in folders if is_cloud(f)]
    for f in folders:
        if f in clouds:
            continue
        name = f.rstrip('"')
        if sys.platform == "win32" and re.fullmatch(r"[A-Za-z]:", name):
            name += "\\"
        p = Path(os.path.realpath(os.path.expanduser(name)))
        if not p.is_dir():
            cloud = cloud_folder(f + ":") and not re.search(r"[/\\]", f)
            raise CantUse(
                f"Not a folder: {f}"
                + (
                    f". A cloud needs a colon: {f}:"
                    if cloud
                    else ". Leave out the backslash at the end of each folder"
                    if '"' in name
                    else ""
                )
            )
        if _within(Path.home().resolve(), p) or any(_within(p, s) for s in system_folders()):
            raise CantUse(f"{p} holds system or program files. Choose another folder, for example Documents.")
        if p not in out:
            out.append(p)
    for a in out:
        for b in out:
            if a != b and _within(a, b):
                raise CantUse(f"{a} is inside {b}. Use one of them.")
    return out + [cloud_folder(c)[1] for c in clouds]


def dropped(text):
    text = text.strip()
    if text.startswith("file://"):
        return [urllib.parse.unquote(x[7:]) for x in text.split()]
    if sys.platform != "win32" and not os.path.isdir(text):
        with contextlib.suppress(ValueError):
            parts = shlex.split(text)
            if re.search(r"['\"\\]", text) or all(map(os.path.isdir, parts)):
                return parts
    return [text.strip("'\"")] if text else []


def ask_folders():
    example, folders = "C:\\Users\\you\\Documents" if sys.platform == "win32" else "~/Documents", []
    if not (sys.stdin and sys.stdin.isatty()):
        stop(f"Add the folders you want to tidy to the command, for example: {example}")
    while True:
        typed = ask(
            "Add another folder, or press Enter to continue: "
            if folders
            else f"Folder to tidy (type it or drag it here, for example {example}): "
        )
        if not typed:
            if not folders:
                stop(f"Add the folders you want to tidy to the command, for example: {example}")
            return folders
        try:
            folders = check_folders([*map(str, folders), *dropped(typed)])
        except CantUse as e:
            print(e)


def share_names(cfg, folders, add=False):
    store = cfg / "folders.json"
    try:
        known, last = json.loads(store.read_text("utf-8"))
    except (OSError, ValueError):
        known, last = {}, []
    before = [known[n] for n in last if n in known]
    if add:
        folders = [*(p if is_cloud(p) else Path(p) for p in before), *(f for f in folders if str(f) not in before)]
        check_folders([str(p) for p in folders if not is_cloud(p) and os.path.isdir(p)])
    if not folders and any(is_cloud(known[n]) or os.path.isdir(known[n]) for n in last if n in known):
        folders = [known[n] for n in last if n in known]
        check_folders([p for p in folders if os.path.isdir(p)])
    folders = folders or ask_folders()
    shares = {}
    for p in folders:
        name = next((n for n, v in known.items() if v == str(p)), None)
        if not name:
            if is_cloud(p):
                base = cloud_folder(p)[0]
            else:
                base = (p.name or p.drive.strip("\\/").replace("\\", " ").rstrip(":")).lstrip("@#.") or "folder"
            name = base
            i = 2
            while name.casefold() in {n.casefold() for n in known}:
                name, i = f"{base} {i}", i + 1
            known[name] = str(p)
        shares[name] = str(p)
    if left := [n for n in last if n in known and n not in shares]:
        print(f"These folders from last time are closed now: {', '.join(left)}. Use --add to keep them open.")
    store.write_text(json.dumps([known, list(shares)], ensure_ascii=False, indent=1), "utf-8")
    return shares


def serve_ai(name, port):
    ai = cli_ai.PROGRAMS[name]
    try:
        models = cli_ai.models(name)
    except cli_ai.CliError as e:
        stop(str(e))
    cfg = config_dir()
    cfg.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = cfg / "ai-key.txt"
    key = store.read_text().strip() if store.exists() else ""
    if not key:
        key = secrets.token_urlsafe(24)
        store.touch(mode=0o600)
        store.write_text(key)
    try:
        server = cli_ai.make_server(name, key, port=port)
    except OSError as e:
        stop(f"Can't use port {port} ({e.strerror}). Try another one with --port.")
    print(
        f"{ai.label} is ready for NAS Tidy on your NAS. Enter there under AI, Connection:\n"
        f"  Server URL  http://{cli_ai.lan_address()}:{port}\n  API key     {key}\n  Model       {models[0]}\n"
        f"File names, and document text if you include it, go to {ai.sends_to}.\n"
        "Keep this window open. Ctrl+C stops it.",
        flush=True,
    )
    server.serve_forever()


def main():
    if sys.argv[1:2] == ["--pdf-text"]:
        import extract

        sys.argv = sys.argv[1:]
        exec(extract._PDF_CHILD, {})
        return None
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Run NAS Tidy on this computer.")
    ap.add_argument("folders", nargs="*", help="folders to tidy (default: same as last time)")
    ap.add_argument("--add", action="store_true", help="add these folders to the ones from last time")
    ap.add_argument("--port", type=int, help="default: 8765 (8766 with --ai)")
    ap.add_argument("--lan", action="store_true", help="open to the network")
    ap.add_argument("--ai", choices=list(cli_ai.PROGRAMS), help="only let NAS Tidy on a NAS use this AI program")
    ap.add_argument("--no-browser", action="store_true", help="don't open the page")
    ap.add_argument("--install-updater", metavar="SERVICE", help="let a systemd service update itself (with sudo)")
    ap.add_argument("--remove-updater", action="store_true", help="undo --install-updater (with sudo)")
    ap.add_argument("--run-updater", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--version", action="version", version=f"NAS Tidy {VERSION}")
    a = ap.parse_args()
    if a.install_updater or a.remove_updater or a.run_updater:
        return update_service(a)
    a.port = a.port if a.port is not None else 8766 if a.ai else 8765
    if not 0 <= a.port < 65536:
        stop(f"There is no port {a.port}. Use a number up to 65535.")
    if a.ai:
        return serve_ai(a.ai, a.port)

    try:
        start(a)
    except CantUse as e:
        stop(str(e))


def update_service(a):
    import updater

    try:
        if a.run_updater:
            updater.serve_request()
        elif a.remove_updater:
            updater.remove()
        else:
            updater.install(a.install_updater)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        stop(getattr(e, "stderr", None) or str(e))


def lock_config(cfg, a):
    global _lock
    try:
        cfg.mkdir(mode=0o700, parents=True, exist_ok=True)
        con = sqlite3.connect(cfg / "lock.db", timeout=0)
        con.execute("BEGIN EXCLUSIVE")
        (cfg / "url.txt").unlink(missing_ok=True)
        _lock = con
    except (OSError, sqlite3.OperationalError) as e:
        if "locked" not in str(e):
            full = "disk I/O" in str(e) and shutil.disk_usage(cfg).free < 1 << 20 or "full" in str(e)
            stop(
                f"The disk with {cfg} is full. Free some space there, then start again."
                if full
                else f"Can't use the folder {cfg}, where NAS Tidy keeps its database: {getattr(e, 'strerror', None) or e}"
            )
        url = (cfg / "url.txt").read_text().partition("\n")[0] if (cfg / "url.txt").exists() else ""
        if not url:
            stop("NAS Tidy is starting already in another window.")
        if not a.no_browser:
            webbrowser.open(url)
        stop(
            f"NAS Tidy is already running: {url}"
            + (" Stop it first to open other folders or to use --lan." if a.folders or a.lan else "")
        )


def start(a):
    folders = check_folders(a.folders)
    cfg = config_dir()
    lock_config(cfg, a)
    sock = socket.socket()
    if sys.platform != "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0" if a.lan else "127.0.0.1", a.port))
    except OSError as e:
        stop(f"Can't use port {a.port} ({e.strerror}). Try another one with --port.")
    shares = share_names(cfg, folders, a.add)

    clouds = {n: p for n, p in shares.items() if is_cloud(p)}
    os.environ.update(
        CONFIG_DIR=str(cfg),
        DATA_ROOT=str(cfg / "none"),
        NAS_TIDY_CLOUDS=json.dumps(clouds),
        NAS_TIDY_SHARES=json.dumps({n: p for n, p in shares.items() if n not in clouds}),
    )
    if a.lan:
        os.environ["NAS_TIDY_LAN"] = "1"
    try:
        import uvicorn
    except ImportError:
        stop("Some parts are missing. Start NAS Tidy with start.sh or start.bat, which installs them.")
    try:
        import storage
        from main import app
    except SystemExit as e:
        stop(str(e))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    for name, path in shares.items():
        print(f"  {name}: {path}" + ("" if name in clouds or os.path.isdir(path) else "  (not connected)"))
    threading.Thread(target=lambda: [storage.connected(n) for n in clouds], daemon=True).start()
    import updater
    import updates

    for folder in [cfg, updater.INBOX] if updater.connected() else [cfg]:
        updater.write(folder / "url.txt", f"{url}\n{VERSION}")
    if a.lan:
        import auth

        print(f"In your network: http://{cli_ai.lan_address()}:{sock.getsockname()[1]}")
        if not auth.on():
            print("Anyone in your network can open NAS Tidy. To change that, set a password under Settings, Login.")
    print(f"NAS Tidy: {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit())
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", server_header=False, proxy_headers=False, timeout_graceful_shutdown=3)
    )
    server.handle_exit = lambda *_: setattr(server, "should_exit", True)
    updates.begin(server.handle_exit)
    server.run(sockets=[sock])
    if updates.ready:
        _lock.close()
        if "NAS_TIDY_SUPERVISED" in os.environ:
            sys.exit(updater.AGAIN)
        sys.exit(updater.supervise(cfg, [*sys.argv[1:], *([] if a.no_browser else ["--no-browser"])]))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
