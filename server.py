"""LocalCloud — Private Personal Cloud Server for Windows 11 & Android (LAN + Tailscale).
Phase 2: Full bidirectional access (Tablet -> PC and PC -> Tablet via WebSocket Agent).
"""

from __future__ import annotations

import asyncio
import base64
import ctypes
import ipaddress
import mimetypes
import os
import platform
import shutil
import socket
import stat
import subprocess
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import (
    Cookie,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import (
    BASE_DIR,
    TOKEN_TTL_SECONDS,
    create_session_token,
    is_setup_complete,
    load_config,
    set_password,
    verify_password,
    verify_session_token,
)

STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE = "lc_session"
LOCAL_DEVICE_ID = "local-pc"
AGENT_CHUNK_SIZE = 384 * 1024  # 384 KB raw (~512 KB base64) per WebSocket frame

app = FastAPI(title="LocalCloud", version="2.0.0")

# Connected Phase-2 companion agents (e.g., Android tablet)
# device_id -> { name, os, connected_at, ws, pending: dict[str, asyncio.Future], lock: asyncio.Lock }
connected_agents: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def _extract_token(request: Request, lc_session: str | None = Cookie(default=None)) -> str | None:
    if lc_session:
        return lc_session
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return request.query_params.get("token")


def require_auth(request: Request, lc_session: str | None = Cookie(default=None)) -> None:
    if not is_setup_complete():
        raise HTTPException(status_code=401, detail="Setup not complete")
    token = _extract_token(request, lc_session)
    if not verify_session_token(token):
        raise HTTPException(status_code=401, detail="Not authenticated")


# ---------------------------------------------------------------------------
# Agent RPC Helpers (PC -> Android Tablet)
# ---------------------------------------------------------------------------

async def call_agent(
    device_id: str,
    action: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 45.0,
) -> dict[str, Any]:
    agent = connected_agents.get(device_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Gerät ist nicht verbunden.")

    req_id = uuid.uuid4().hex
    loop = asyncio.get_running_loop()
    fut: asyncio.Future[dict[str, Any]] = loop.create_future()
    agent["pending"][req_id] = fut

    try:
        async with agent["lock"]:
            await agent["ws"].send_json({
                "req_id": req_id,
                "action": action,
                "payload": payload or {},
            })
        resp = await asyncio.wait_for(fut, timeout=timeout)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Zeitüberschreitung bei Verbindung zum Tablet.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Tablet-Verbindungsfehler: {exc}")
    finally:
        agent["pending"].pop(req_id, None)

    if not resp.get("ok"):
        raise HTTPException(status_code=400, detail=resp.get("error") or "Tablet-Fehler.")
    return resp.get("data") or {}


async def stream_agent_file_bytes(device_id: str, path: str, start: int = 0, end: int | None = None):
    offset = start
    while True:
        length = AGENT_CHUNK_SIZE
        if end is not None:
            remaining = end - offset + 1
            if remaining <= 0:
                break
            length = min(length, remaining)
        data = await call_agent(device_id, "read_file", {
            "path": path,
            "offset": offset,
            "length": length,
        })
        chunk_b64 = data.get("chunk_b64") or ""
        if chunk_b64:
            raw = base64.b64decode(chunk_b64)
            offset += len(raw)
            yield raw
        if data.get("eof") or not chunk_b64:
            break


async def write_file_to_agent(device_id: str, dest_path: str, local_file: Path) -> None:
    offset = 0
    first = True
    with local_file.open("rb") as f:
        while True:
            chunk = f.read(AGENT_CHUNK_SIZE)
            if not chunk and not first:
                break
            await call_agent(device_id, "write_file", {
                "path": dest_path,
                "offset": offset,
                "truncate": first,
                "chunk_b64": base64.b64encode(chunk).decode("ascii"),
            })
            offset += len(chunk)
            first = False
            if not chunk:
                break


async def transfer_pc_to_agent(src: Path, dest_device: str, dest_dir: str) -> str:
    dest_dir_clean = dest_dir.rstrip("/")
    target_path = f"{dest_dir_clean}/{src.name}"
    if src.is_dir():
        await call_agent(dest_device, "mkdir", {"path": dest_dir, "name": src.name, "exist_ok": True})
        for child in src.iterdir():
            await transfer_pc_to_agent(child, dest_device, target_path)
    else:
        await write_file_to_agent(dest_device, target_path, src)
    return target_path


async def transfer_agent_to_pc(src_device: str, src_path: str, dest_dir: Path) -> Path:
    info = await call_agent(src_device, "stat", {"path": src_path})
    name = info.get("name") or Path(src_path).name
    is_dir = bool(info.get("is_dir"))
    dest = _unique_destination(dest_dir, name)
    if is_dir:
        dest.mkdir(parents=True, exist_ok=True)
        listing = await call_agent(src_device, "list", {"path": src_path, "show_hidden": True})
        for item in listing.get("items") or []:
            await transfer_agent_to_pc(src_device, item["path"], dest)
    else:
        with dest.open("wb") as out:
            async for chunk in stream_agent_file_bytes(src_device, src_path):
                out.write(chunk)
    return dest


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v", ".ogv"}
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"}
PDF_EXTS = {".pdf"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"}
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".log", ".csv", ".xml", ".html", ".htm", ".css", ".js", ".ts", ".jsx",
    ".tsx", ".py", ".java", ".kt", ".go", ".rs", ".c", ".cpp", ".h", ".hpp", ".cs",
    ".sh", ".bat", ".ps1", ".sql", ".env", ".gitignore", ".dockerfile",
}


def classify_file(path: Path, is_dir: bool) -> str:
    if is_dir:
        return "folder"
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in PDF_EXTS:
        return "pdf"
    if ext in ARCHIVE_EXTS:
        return "archive"
    if ext in TEXT_EXTS:
        return "text"
    return "other"


def is_hidden_entry(entry: os.DirEntry[str]) -> bool:
    if entry.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            attrs = entry.stat(follow_symlinks=False).st_file_attributes
            return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))
        except OSError:
            return False
    return False


def get_windows_volume_label(drive_root: str) -> str:
    if os.name != "nt":
        return ""
    try:
        buf = ctypes.create_unicode_buffer(261)
        res = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(drive_root),
            buf,
            261,
            None,
            None,
            None,
            None,
            0,
        )
        return buf.value if res else ""
    except Exception:
        return ""


def list_drives() -> list[dict[str, Any]]:
    drives: list[dict[str, Any]] = []
    if os.name == "nt":
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if bitmask & (1 << i):
                letter = chr(ord("A") + i)
                root = f"{letter}:\\"
                try:
                    usage = shutil.disk_usage(root)
                    label = get_windows_volume_label(root) or "Lokaler Datenträger"
                    drives.append({
                        "name": f"{label} ({letter}:)",
                        "letter": f"{letter}:",
                        "path": root,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                    })
                except OSError:
                    continue
    else:
        candidates = [("/", "System (/)"), (str(Path.home()), "Persönlicher Ordner")]
        seen: set[str] = set()
        for p_str, label in candidates:
            p = Path(p_str)
            if p.exists() and p_str not in seen:
                seen.add(p_str)
                try:
                    usage = shutil.disk_usage(p)
                    drives.append({
                        "name": label,
                        "letter": p_str,
                        "path": p_str,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                    })
                except OSError:
                    continue
    return drives


def list_quick_access() -> list[dict[str, str]]:
    home = Path.home()
    candidates = [
        ("Benutzer", home, "home"),
        ("Desktop", home / "Desktop", "desktop"),
        ("Dokumente", home / "Documents", "documents"),
        ("Downloads", home / "Downloads", "downloads"),
        ("Bilder", home / "Pictures", "pictures"),
        ("Videos", home / "Videos", "videos"),
        ("Musik", home / "Music", "music"),
    ]
    items: list[dict[str, str]] = []
    for label, path, icon in candidates:
        if path.exists() and path.is_dir():
            items.append({"name": label, "path": str(path), "icon": icon})
    return items


def resolve_path(raw_path: str | None) -> Path:
    if not raw_path or raw_path.strip() == "":
        drives = list_drives()
        if drives:
            return Path(drives[0]["path"])
        return Path.home()
    cleaned = raw_path.strip()
    if os.name == "nt" and len(cleaned) == 2 and cleaned[1] == ":":
        cleaned += "\\"
    p = Path(cleaned)
    try:
        return p.resolve()
    except OSError:
        return p


def build_breadcrumbs(path: Path) -> list[dict[str, str]]:
    crumbs: list[dict[str, str]] = []
    parts = path.parts
    if not parts:
        return crumbs
    current = Path(parts[0])
    label = parts[0].rstrip("\\") if os.name == "nt" else parts[0]
    crumbs.append({"name": label or "/", "path": str(current)})
    for part in parts[1:]:
        current = current / part
        crumbs.append({"name": part, "path": str(current)})
    return crumbs


def sort_file_items(items: list[dict[str, Any]], sort: str, order: str) -> tuple[list[dict[str, Any]], int, int]:
    reverse = order == "desc"

    def sort_key(item: dict[str, Any]) -> Any:
        if sort == "size":
            return item.get("size", 0)
        if sort == "mtime":
            return item.get("mtime", 0)
        if sort == "type":
            return (item.get("category", "other"), (item.get("name") or "").lower())
        return (item.get("name") or "").lower()

    folders = sorted([i for i in items if i.get("is_dir")], key=sort_key, reverse=reverse)
    files = sorted([i for i in items if not i.get("is_dir")], key=sort_key, reverse=reverse)
    return folders + files, len(folders), len(files)


def detect_network_addresses(port: int) -> dict[str, Any]:
    lan_ips: list[str] = []
    tailscale_ips: list[str] = []
    tailscale_cgnat = ipaddress.ip_network("100.64.0.0/10")

    def classify_ip(ip_str: str) -> None:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return
        if ip.version != 4 or ip.is_loopback or ip.is_link_local:
            return
        if ip in tailscale_cgnat:
            if ip_str not in tailscale_ips:
                tailscale_ips.append(ip_str)
        elif ip.is_private:
            if ip_str not in lan_ips:
                lan_ips.append(ip_str)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            classify_ip(s.getsockname()[0])
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            classify_ip(info[4][0])
    except OSError:
        pass

    tailscale_dns = None
    try:
        out = subprocess.check_output(
            ["tailscale", "ip", "-4"], stderr=subprocess.DEVNULL, timeout=1.5, text=True
        )
        for line in out.splitlines():
            classify_ip(line.strip())
    except Exception:
        pass

    try:
        out = subprocess.check_output(
            ["tailscale", "status", "--json"], stderr=subprocess.DEVNULL, timeout=1.5, text=True
        )
        import json as _json
        st = _json.loads(out)
        dns = (st.get("Self") or {}).get("DNSName")
        if dns:
            tailscale_dns = dns.rstrip(".")
    except Exception:
        pass

    return {
        "port": port,
        "hostname": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
        "lan_urls": [f"http://{ip}:{port}" for ip in lan_ips],
        "tailscale_urls": [f"http://{ip}:{port}" for ip in tailscale_ips]
        + ([f"http://{tailscale_dns}:{port}"] if tailscale_dns else []),
    }


def _unique_destination(dest_dir: Path, name: str) -> Path:
    candidate = dest_dir / name
    if not candidate.exists():
        return candidate
    stem = Path(name).stem
    suffix = Path(name).suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------

class PasswordBody(BaseModel):
    password: str


class ChangePasswordBody(BaseModel):
    current_password: str
    new_password: str


class MkdirBody(BaseModel):
    path: str
    name: str
    device: str = LOCAL_DEVICE_ID


class RenameBody(BaseModel):
    path: str
    new_name: str
    device: str = LOCAL_DEVICE_ID


class BatchPathsBody(BaseModel):
    paths: list[str]
    device: str = LOCAL_DEVICE_ID


class TransferBody(BaseModel):
    sources: list[str]
    destination: str
    source_device: str = LOCAL_DEVICE_ID
    destination_device: str = LOCAL_DEVICE_ID


class PowerActionBody(BaseModel):
    action: str  # "shutdown" | "restart" | "sleep" | "cancel"
    delay_seconds: int = 10


# ---------------------------------------------------------------------------
# Auth Routes
# ---------------------------------------------------------------------------

@app.get("/api/auth/status")
def auth_status(request: Request, lc_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    cfg = load_config()
    setup_done = is_setup_complete()
    token = _extract_token(request, lc_session)
    authed = setup_done and verify_session_token(token)
    return {
        "setup_complete": setup_done,
        "authenticated": authed,
        "device_name": cfg.get("device_name", "PC"),
    }


@app.post("/api/auth/setup")
def auth_setup(body: PasswordBody, response: Response) -> dict[str, Any]:
    if is_setup_complete():
        raise HTTPException(status_code=400, detail="Passwort wurde bereits eingerichtet.")
    pw = body.password.strip()
    if len(pw) < 4:
        raise HTTPException(status_code=400, detail="Das Passwort muss mindestens 4 Zeichen lang sein.")
    set_password(pw)
    token = create_session_token()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=TOKEN_TTL_SECONDS,
    )
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(body: PasswordBody, response: Response) -> dict[str, Any]:
    if not is_setup_complete():
        raise HTTPException(status_code=400, detail="Bitte zuerst die Ersteinrichtung abschließen.")
    if not verify_password(body.password):
        raise HTTPException(status_code=401, detail="Falsches Passwort.")
    token = create_session_token()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=TOKEN_TTL_SECONDS,
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.post("/api/auth/password", dependencies=[Depends(require_auth)])
def auth_change_password(body: ChangePasswordBody) -> dict[str, Any]:
    if not verify_password(body.current_password):
        raise HTTPException(status_code=401, detail="Aktuelles Passwort ist falsch.")
    if len(body.new_password.strip()) < 4:
        raise HTTPException(status_code=400, detail="Neues Passwort muss mindestens 4 Zeichen lang sein.")
    set_password(body.new_password.strip())
    return {"ok": True}


# ---------------------------------------------------------------------------
# System / Network / Devices Routes
# ---------------------------------------------------------------------------

@app.get("/api/drives", dependencies=[Depends(require_auth)])
async def api_drives(device: str = Query(default=LOCAL_DEVICE_ID)) -> dict[str, Any]:
    if device != LOCAL_DEVICE_ID:
        return await call_agent(device, "drives")
    return {
        "drives": list_drives(),
        "quick_access": list_quick_access(),
    }


@app.get("/api/network", dependencies=[Depends(require_auth)])
def api_network() -> dict[str, Any]:
    cfg = load_config()
    info = detect_network_addresses(cfg.get("port", 8420))
    info["device_name"] = cfg.get("device_name", "PC")
    info["agent_token"] = cfg.get("agent_token")
    return info


@app.get("/api/devices", dependencies=[Depends(require_auth)])
def api_devices() -> dict[str, Any]:
    cfg = load_config()
    devices = [
        {
            "id": LOCAL_DEVICE_ID,
            "name": cfg.get("device_name", "Dieser PC"),
            "type": "pc",
            "online": True,
            "os": f"{platform.system()} {platform.release()}",
        }
    ]
    for dev_id, meta in connected_agents.items():
        devices.append({
            "id": dev_id,
            "name": meta.get("name", "Android-Tablet"),
            "type": "tablet",
            "online": True,
            "os": meta.get("os", "Android"),
        })
    return {"devices": devices}


async def _delayed_windows_sleep() -> None:
    await asyncio.sleep(1.5)
    subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])


@app.post("/api/system/power", dependencies=[Depends(require_auth)])
async def api_system_power(body: PowerActionBody) -> dict[str, Any]:
    action = body.action.strip().lower()
    delay = max(0, min(int(body.delay_seconds), 300))

    if action not in {"shutdown", "restart", "sleep", "cancel"}:
        raise HTTPException(status_code=400, detail="Unbekannte Energie-Aktion.")

    if os.name != "nt":
        raise HTTPException(
            status_code=501,
            detail="Energieoptionen (Herunterfahren/Neustart/Standby) sind für Windows 11 eingerichtet.",
        )

    try:
        if action == "shutdown":
            subprocess.run(
                ["shutdown", "/s", "/t", str(delay), "/c", "LocalCloud: Herunterfahren ausgelöst"],
                check=True,
                capture_output=True,
            )
            return {"ok": True, "message": f"PC fährt in {delay} Sekunden herunter.", "delay": delay}
        if action == "restart":
            subprocess.run(
                ["shutdown", "/r", "/t", str(delay), "/c", "LocalCloud: Neustart ausgelöst"],
                check=True,
                capture_output=True,
            )
            return {"ok": True, "message": f"PC startet in {delay} Sekunden neu.", "delay": delay}
        if action == "sleep":
            asyncio.create_task(_delayed_windows_sleep())
            return {"ok": True, "message": "PC wechselt in den Energiesparmodus...", "delay": 0}
        if action == "cancel":
            res = subprocess.run(["shutdown", "/a"], capture_output=True)
            if res.returncode != 0:
                return {"ok": False, "message": "Kein aktives Herunterfahren zum Abbrechen."}
            return {"ok": True, "message": "Herunterfahren wurde abgebrochen."}
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"Windows-Befehl fehlgeschlagen: {exc}")

    return {"ok": True}


# ---------------------------------------------------------------------------
# File Browsing & Operations (PC + Remote Android Agent)
# ---------------------------------------------------------------------------

@app.get("/api/files", dependencies=[Depends(require_auth)])
async def api_list_files(
    path: str = Query(default=""),
    sort: str = Query(default="name"),
    order: str = Query(default="asc"),
    show_hidden: bool = Query(default=False),
    device: str = Query(default=LOCAL_DEVICE_ID),
) -> dict[str, Any]:
    if device != LOCAL_DEVICE_ID:
        data = await call_agent(device, "list", {"path": path, "show_hidden": show_hidden})
        raw_items = data.get("items") or []
        for item in raw_items:
            if "category" not in item:
                item["category"] = classify_file(Path(item["name"]), bool(item.get("is_dir")))
        combined, n_folders, n_files = sort_file_items(raw_items, sort, order)
        data["items"] = combined
        data["total_folders"] = n_folders
        data["total_files"] = n_files
        return data

    target = resolve_path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Pfad nicht gefunden.")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="Pfad ist kein Ordner.")

    items: list[dict[str, Any]] = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if not show_hidden and is_hidden_entry(entry):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    is_dir = entry.is_dir(follow_symlinks=False)
                    p = Path(entry.path)
                    mime, _ = mimetypes.guess_type(entry.name)
                    items.append({
                        "name": entry.name,
                        "path": str(p),
                        "is_dir": is_dir,
                        "size": 0 if is_dir else st.st_size,
                        "mtime": st.st_mtime,
                        "category": classify_file(p, is_dir),
                        "mime": mime or "application/octet-stream",
                        "ext": "" if is_dir else p.suffix.lower().lstrip("."),
                    })
                except (PermissionError, OSError):
                    continue
    except PermissionError:
        raise HTTPException(status_code=403, detail="Zugriff auf diesen Ordner verweigert.")

    combined, n_folders, n_files = sort_file_items(items, sort, order)
    parent = str(target.parent) if target.parent != target else None
    return {
        "path": str(target),
        "parent": parent,
        "breadcrumbs": build_breadcrumbs(target),
        "items": combined,
        "total_folders": n_folders,
        "total_files": n_files,
    }


@app.get("/api/search", dependencies=[Depends(require_auth)])
async def api_search(
    path: str = Query(default=""),
    q: str = Query(default=""),
    show_hidden: bool = Query(default=False),
    device: str = Query(default=LOCAL_DEVICE_ID),
) -> dict[str, Any]:
    if device != LOCAL_DEVICE_ID:
        data = await call_agent(device, "search", {"path": path, "q": q, "show_hidden": show_hidden})
        for item in data.get("items") or []:
            if "category" not in item:
                item["category"] = classify_file(Path(item["name"]), bool(item.get("is_dir")))
        return data

    query = q.strip().lower()
    if not query:
        return {"items": [], "truncated": False}
    root = resolve_path(path)
    if not root.exists() or not root.is_dir():
        raise HTTPException(status_code=404, detail="Suchpfad nicht gefunden.")

    results: list[dict[str, Any]] = []
    max_results = 200
    max_depth = 8
    root_depth = len(root.parts)

    for dirpath, dirnames, filenames in os.walk(root):
        cur = Path(dirpath)
        depth = len(cur.parts) - root_depth
        if not show_hidden:
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        if depth >= max_depth:
            dirnames[:] = []

        for name in dirnames + filenames:
            if not show_hidden and name.startswith("."):
                continue
            if query in name.lower():
                p = cur / name
                try:
                    st = p.stat()
                    is_dir = p.is_dir()
                    mime, _ = mimetypes.guess_type(name)
                    results.append({
                        "name": name,
                        "path": str(p),
                        "rel_dir": str(cur.relative_to(root)) if cur != root else "",
                        "is_dir": is_dir,
                        "size": 0 if is_dir else st.st_size,
                        "mtime": st.st_mtime,
                        "category": classify_file(p, is_dir),
                        "mime": mime or "application/octet-stream",
                        "ext": "" if is_dir else p.suffix.lower().lstrip("."),
                    })
                except OSError:
                    continue
                if len(results) >= max_results:
                    return {"items": results, "truncated": True}

    return {"items": results, "truncated": False}


@app.post("/api/upload", dependencies=[Depends(require_auth)])
async def api_upload(
    path: str = Form(...),
    device: str = Form(default=LOCAL_DEVICE_ID),
    files: list[UploadFile] = File(...),
) -> dict[str, Any]:
    saved: list[str] = []
    if device != LOCAL_DEVICE_ID:
        dest_dir = path.rstrip("/")
        for upload in files:
            filename = Path(upload.filename or "upload").name
            target_path = f"{dest_dir}/{filename}"
            offset = 0
            first = True
            try:
                while True:
                    chunk = await upload.read(AGENT_CHUNK_SIZE)
                    if not chunk and not first:
                        break
                    await call_agent(device, "write_file", {
                        "path": target_path,
                        "offset": offset,
                        "truncate": first,
                        "chunk_b64": base64.b64encode(chunk).decode("ascii"),
                    })
                    offset += len(chunk)
                    first = False
                    if not chunk:
                        break
                saved.append(target_path)
            finally:
                await upload.close()
        return {"ok": True, "saved": saved}

    dest_dir_p = resolve_path(path)
    if not dest_dir_p.exists() or not dest_dir_p.is_dir():
        raise HTTPException(status_code=404, detail="Zielordner nicht gefunden.")

    for upload in files:
        filename = Path(upload.filename or "upload").name
        target = _unique_destination(dest_dir_p, filename)
        try:
            with target.open("wb") as out:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            saved.append(str(target))
        except PermissionError:
            raise HTTPException(status_code=403, detail=f"Keine Schreibberechtigung für {filename}.")
        finally:
            await upload.close()
    return {"ok": True, "saved": saved}


@app.get("/api/download", dependencies=[Depends(require_auth)])
async def api_download(
    path: str = Query(...),
    device: str = Query(default=LOCAL_DEVICE_ID),
) -> Response:
    if device != LOCAL_DEVICE_ID:
        info = await call_agent(device, "stat", {"path": path})
        name = info.get("name") or Path(path).name
        mime, _ = mimetypes.guess_type(name)
        return StreamingResponse(
            stream_agent_file_bytes(device, path),
            media_type=mime or "application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
        )

    target = resolve_path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Datei nicht gefunden.")
    if target.is_dir():
        return _zip_response([target], f"{target.name}.zip")
    mime, _ = mimetypes.guess_type(target.name)
    return FileResponse(
        path=target,
        media_type=mime or "application/octet-stream",
        filename=target.name,
    )


@app.get("/api/raw", dependencies=[Depends(require_auth)])
async def api_raw(
    request: Request,
    path: str = Query(...),
    device: str = Query(default=LOCAL_DEVICE_ID),
) -> Response:
    """Stream a file inline with HTTP Range support (both PC and Android Tablet)."""
    if device != LOCAL_DEVICE_ID:
        info = await call_agent(device, "stat", {"path": path})
        file_size = int(info.get("size") or 0)
        name = info.get("name") or Path(path).name
        mime, _ = mimetypes.guess_type(name)
        content_type = mime or "application/octet-stream"
        range_header = request.headers.get("range")
        if not range_header:
            return StreamingResponse(
                stream_agent_file_bytes(device, path),
                media_type=content_type,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(file_size),
                    "Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}",
                },
            )
        start, end = _parse_range_header(range_header, file_size)
        return StreamingResponse(
            stream_agent_file_bytes(device, path, start=start, end=end),
            status_code=206,
            media_type=content_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(end - start + 1),
            },
        )

    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Datei nicht gefunden.")

    file_size = target.stat().st_size
    mime, _ = mimetypes.guess_type(target.name)
    content_type = mime or "application/octet-stream"
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(
            path=target,
            media_type=content_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(target.name)}",
            },
        )

    start, end = _parse_range_header(range_header, file_size)
    chunk_len = end - start + 1

    def iter_range():
        with target.open("rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                data = f.read(min(256 * 1024, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        iter_range(),
        status_code=206,
        media_type=content_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk_len),
        },
    )


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int]:
    try:
        units, _, range_spec = range_header.partition("=")
        if units.strip().lower() != "bytes":
            raise ValueError()
        start_str, _, end_str = range_spec.split(",")[0].partition("-")
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        start = max(0, start)
        end = min(file_size - 1, end)
        if start > end or start >= file_size:
            raise HTTPException(status_code=416, detail="Requested Range Not Satisfiable")
        return start, end
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Range header")


@app.get("/api/text", dependencies=[Depends(require_auth)])
async def api_text(
    path: str = Query(...),
    device: str = Query(default=LOCAL_DEVICE_ID),
) -> dict[str, Any]:
    max_bytes = 512 * 1024
    if device != LOCAL_DEVICE_ID:
        data = await call_agent(device, "read_file", {"path": path, "offset": 0, "length": max_bytes})
        raw = base64.b64decode(data.get("chunk_b64") or "")
        size = int(data.get("size") or len(raw))
        return {
            "content": raw.decode("utf-8", errors="replace"),
            "truncated": size > max_bytes,
            "size": size,
        }

    target = resolve_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Datei nicht gefunden.")
    size = target.stat().st_size
    with target.open("rb") as f:
        raw = f.read(max_bytes)
    return {
        "content": raw.decode("utf-8", errors="replace"),
        "truncated": size > max_bytes,
        "size": size,
    }


def _zip_response(paths: list[Path], zip_name: str) -> Response:
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in paths:
            if not p.exists():
                continue
            if p.is_file():
                zf.write(p, arcname=p.name)
            elif p.is_dir():
                for root_dir, _, filenames in os.walk(p):
                    for fn in filenames:
                        fp = Path(root_dir) / fn
                        rel = fp.relative_to(p.parent)
                        try:
                            zf.write(fp, arcname=str(rel))
                        except OSError:
                            continue
    tmp.seek(0)

    def iter_zip():
        try:
            while True:
                chunk = tmp.read(256 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            tmp.close()

    return StreamingResponse(
        iter_zip(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(zip_name)}"},
    )


@app.post("/api/download-zip", dependencies=[Depends(require_auth)])
async def api_download_zip(body: BatchPathsBody) -> Response:
    if body.device != LOCAL_DEVICE_ID:
        tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p_str in body.paths:
                buf = bytearray()
                async for chunk in stream_agent_file_bytes(body.device, p_str):
                    buf.extend(chunk)
                zf.writestr(Path(p_str).name, bytes(buf))
        tmp.seek(0)

        def iter_remote_zip():
            try:
                while True:
                    chunk = tmp.read(256 * 1024)
                    if not chunk:
                        break
                    yield chunk
            finally:
                tmp.close()

        return StreamingResponse(
            iter_remote_zip(),
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename*=UTF-8''LocalCloud-Tablet.zip"},
        )

    resolved = [resolve_path(p) for p in body.paths]
    existing = [p for p in resolved if p.exists()]
    if not existing:
        raise HTTPException(status_code=404, detail="Keine gültigen Dateien ausgewählt.")
    zip_name = f"{existing[0].name}.zip" if len(existing) == 1 else "LocalCloud-Auswahl.zip"
    return _zip_response(existing, zip_name)


@app.post("/api/mkdir", dependencies=[Depends(require_auth)])
async def api_mkdir(body: MkdirBody) -> dict[str, Any]:
    if body.device != LOCAL_DEVICE_ID:
        return await call_agent(body.device, "mkdir", {"path": body.path, "name": body.name})

    parent = resolve_path(body.path)
    name = body.name.strip()
    if not name or "/" in name or "\\" in name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Ungültiger Ordnername.")
    new_dir = parent / name
    if new_dir.exists():
        raise HTTPException(status_code=409, detail="Ein Element mit diesem Namen existiert bereits.")
    try:
        new_dir.mkdir(parents=False)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Keine Berechtigung zum Erstellen.")
    return {"ok": True, "path": str(new_dir)}


@app.post("/api/rename", dependencies=[Depends(require_auth)])
async def api_rename(body: RenameBody) -> dict[str, Any]:
    if body.device != LOCAL_DEVICE_ID:
        return await call_agent(body.device, "rename", {"path": body.path, "new_name": body.new_name})

    target = resolve_path(body.path)
    new_name = body.new_name.strip()
    if not target.exists():
        raise HTTPException(status_code=404, detail="Element nicht gefunden.")
    if not new_name or "/" in new_name or "\\" in new_name or new_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Ungültiger Name.")
    dest = target.parent / new_name
    if dest.exists():
        raise HTTPException(status_code=409, detail="Name existiert bereits.")
    try:
        target.rename(dest)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Umbenennen nicht erlaubt.")
    return {"ok": True, "path": str(dest)}


@app.post("/api/move", dependencies=[Depends(require_auth)])
async def api_move(body: TransferBody) -> dict[str, Any]:
    # Cross-device transfer (PC <-> Tablet)
    if body.source_device != body.destination_device:
        await _cross_device_transfer(body, delete_source=True)
        return {"ok": True}

    if body.source_device != LOCAL_DEVICE_ID:
        return await call_agent(body.source_device, "move", {
            "sources": body.sources,
            "destination": body.destination,
        })

    dest_dir = resolve_path(body.destination)
    if not dest_dir.exists() or not dest_dir.is_dir():
        raise HTTPException(status_code=404, detail="Zielordner nicht gefunden.")
    moved: list[str] = []
    for src_str in body.sources:
        src = resolve_path(src_str)
        if not src.exists():
            continue
        if src == dest_dir or dest_dir.is_relative_to(src):
            raise HTTPException(status_code=400, detail="Ein Ordner kann nicht in sich selbst verschoben werden.")
        dest = _unique_destination(dest_dir, src.name)
        try:
            shutil.move(str(src), str(dest))
            moved.append(str(dest))
        except PermissionError:
            raise HTTPException(status_code=403, detail=f"Verschieben verweigert: {src.name}")
    return {"ok": True, "moved": moved}


@app.post("/api/copy", dependencies=[Depends(require_auth)])
async def api_copy(body: TransferBody) -> dict[str, Any]:
    if body.source_device != body.destination_device:
        await _cross_device_transfer(body, delete_source=False)
        return {"ok": True}

    if body.source_device != LOCAL_DEVICE_ID:
        return await call_agent(body.source_device, "copy", {
            "sources": body.sources,
            "destination": body.destination,
        })

    dest_dir = resolve_path(body.destination)
    if not dest_dir.exists() or not dest_dir.is_dir():
        raise HTTPException(status_code=404, detail="Zielordner nicht gefunden.")
    copied: list[str] = []
    for src_str in body.sources:
        src = resolve_path(src_str)
        if not src.exists():
            continue
        if src.is_dir() and dest_dir.is_relative_to(src):
            raise HTTPException(status_code=400, detail="Ein Ordner kann nicht in sich selbst kopiert werden.")
        dest = _unique_destination(dest_dir, src.name)
        try:
            if src.is_dir():
                shutil.copytree(src, dest)
            else:
                shutil.copy2(src, dest)
            copied.append(str(dest))
        except PermissionError:
            raise HTTPException(status_code=403, detail=f"Kopieren verweigert: {src.name}")
    return {"ok": True, "copied": copied}


async def _cross_device_transfer(body: TransferBody, delete_source: bool) -> None:
    if body.source_device == LOCAL_DEVICE_ID and body.destination_device != LOCAL_DEVICE_ID:
        # PC -> Tablet
        for src_str in body.sources:
            src = resolve_path(src_str)
            if not src.exists():
                continue
            await transfer_pc_to_agent(src, body.destination_device, body.destination)
            if delete_source:
                if src.is_dir():
                    shutil.rmtree(src)
                else:
                    src.unlink()
    elif body.source_device != LOCAL_DEVICE_ID and body.destination_device == LOCAL_DEVICE_ID:
        # Tablet -> PC
        dest_dir = resolve_path(body.destination)
        if not dest_dir.exists() or not dest_dir.is_dir():
            raise HTTPException(status_code=404, detail="Zielordner auf dem PC nicht gefunden.")
        for src_str in body.sources:
            await transfer_agent_to_pc(body.source_device, src_str, dest_dir)
        if delete_source:
            await call_agent(body.source_device, "delete", {"paths": body.sources})
    else:
        raise HTTPException(status_code=400, detail="Direkter Transfer zwischen zwei Tablets wird nicht unterstützt.")


@app.post("/api/delete", dependencies=[Depends(require_auth)])
async def api_delete(body: BatchPathsBody) -> dict[str, Any]:
    if body.device != LOCAL_DEVICE_ID:
        return await call_agent(body.device, "delete", {"paths": body.paths})

    deleted: list[str] = []
    for p_str in body.paths:
        target = resolve_path(p_str)
        if not target.exists():
            continue
        if target.parent == target:
            raise HTTPException(status_code=400, detail="Laufwerks-Stammverzeichnis kann nicht gelöscht werden.")
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            deleted.append(str(target))
        except PermissionError:
            raise HTTPException(status_code=403, detail=f"Löschen verweigert: {target.name}")
    return {"ok": True, "deleted": deleted}


# ---------------------------------------------------------------------------
# Phase 2: WebSocket Endpoint for Android Companion Agent
# ---------------------------------------------------------------------------

@app.websocket("/ws/agent")
async def ws_agent(websocket: WebSocket) -> None:
    cfg = load_config()
    token = websocket.query_params.get("token", "")
    if not token or token != cfg.get("agent_token"):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    device_id = websocket.query_params.get("device_id", "android-tablet")
    device_name = websocket.query_params.get("name", "Android-Tablet")
    device_os = websocket.query_params.get("os", "Android")

    # Replace any stale connection with same device_id
    old = connected_agents.pop(device_id, None)
    if old:
        for fut in old["pending"].values():
            if not fut.done():
                fut.set_exception(ConnectionError("Replaced by new connection"))

    agent_entry: dict[str, Any] = {
        "name": device_name,
        "os": device_os,
        "connected_at": time.time(),
        "ws": websocket,
        "pending": {},
        "lock": asyncio.Lock(),
    }
    connected_agents[device_id] = agent_entry

    try:
        while True:
            msg = await websocket.receive_json()
            if msg.get("type") == "ping":
                async with agent_entry["lock"]:
                    await websocket.send_json({"type": "pong", "ts": time.time()})
                continue
            req_id = msg.get("req_id")
            if req_id and req_id in agent_entry["pending"]:
                fut = agent_entry["pending"][req_id]
                if not fut.done():
                    fut.set_result(msg)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        for fut in agent_entry["pending"].values():
            if not fut.done():
                fut.set_exception(ConnectionError("Agent disconnected"))
        if connected_agents.get(device_id) is agent_entry:
            connected_agents.pop(device_id, None)


# ---------------------------------------------------------------------------
# Static Frontend & SPA Fallback
# ---------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.json")
def manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


if __name__ == "__main__":
    import uvicorn

    cfg = load_config()
    port = int(cfg.get("port", 8420))
    host = cfg.get("host", "0.0.0.0")
    net = detect_network_addresses(port)
    print("\n========================================")
    print("  LocalCloud v2 gestartet!")
    print(f"  Lokal am PC:    http://localhost:{port}")
    for u in net["lan_urls"]:
        print(f"  Im Heim-WLAN:   {u}")
    for u in net["tailscale_urls"]:
        print(f"  Über Tailscale: {u}")
    print(f"  Tablet-Token:   {cfg.get('agent_token')}")
    print("========================================\n")
    uvicorn.run(app, host=host, port=port, log_level="warning")
