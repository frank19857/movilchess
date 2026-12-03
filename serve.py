"""Arranca MovilChess.

Uso:
    py serve.py                 # red local (HTTP)
    py serve.py --tunnel        # + túnel HTTPS para instalar la PWA en el celular
    py serve.py --port 8080 --no-open

Con `--tunnel` se usa cloudflared (https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
para publicar el servidor local con HTTPS. El QR que se muestra ya apunta a esa URL,
por lo que el celular puede instalar la PWA de verdad.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# La consola de Windows usa cp1252 por defecto y no puede imprimir el QR ASCII.
# Cambiamos la página de códigos de la consola (no solo la de Python) para que
# los bloques del QR se vean bien incluso en PowerShell 5.1.
if sys.platform == "win32" and sys.stdout.isatty():
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import qrcode  # noqa: E402
import uvicorn  # noqa: E402

from backend.main import app, local_ipv4_addresses, runtime  # noqa: E402

TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def pick_port(host: str, preferred: int) -> int:
    """Devuelve el primer puerto libre desde `preferred`."""
    for offset in range(0, 25):
        port = preferred + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
                return port
            except OSError:
                continue
    raise SystemExit(f"No hay puertos libres desde {preferred}.")


def find_cloudflared() -> Optional[str]:
    exe = shutil.which("cloudflared")
    if exe:
        return exe
    candidates = [
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
        Path.home() / "cloudflared.exe",
        Path("/usr/local/bin/cloudflared"),
        Path("/usr/bin/cloudflared"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def start_tunnel(port: int, holder: dict) -> Optional[subprocess.Popen]:
    exe = find_cloudflared()
    if not exe:
        print("\n[!] No se encontró cloudflared; se continúa sin túnel HTTPS.")
        print("    Instálalo con: winget install --id Cloudflare.cloudflared")
        return None

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        proc = subprocess.Popen(
            [exe, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
    except OSError as exc:
        print(f"[!] No se pudo iniciar cloudflared: {exc}")
        return None

    def pump() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            match = TUNNEL_RE.search(line)
            if match and not holder.get("url"):
                holder["url"] = match.group(0).rstrip("/")
                holder["event"].set()

    threading.Thread(target=pump, name="cloudflared-log", daemon=True).start()
    return proc


async def wait_for_tunnel(holder: dict, timeout: float = 30.0) -> Optional[str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if holder.get("url"):
            return holder["url"]
        await asyncio.sleep(0.2)
    return holder.get("url")


async def adopt_tunnel(holder: dict) -> None:
    """Publica la URL en la app aunque cloudflared tarde en responder."""
    while not holder.get("url"):
        await asyncio.sleep(0.5)
    runtime["public_url"] = holder["url"].rstrip("/")
    runtime["tunnel"] = True


def print_qr(url: str) -> None:
    try:
        qr = qrcode.QRCode(border=1, box_size=1)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True, tty=False)
    except Exception:
        pass


def print_banner(port: int, tunnel_url: Optional[str], tunnel_requested: bool) -> None:
    local = f"http://localhost:{port}"
    lan = local_ipv4_addresses()
    print("\n" + "=" * 58)
    print("  MovilChess - Ajedrez online")
    print("=" * 58)
    print(f"  Local:  {local}")
    if lan:
        print(f"  Red:    http://{lan[0]}:{port}")
    if tunnel_url:
        print(f"  HTTPS:  {tunnel_url}")
        primary = tunnel_url
        print("\n  PWA instalable: escanea este QR con el celular.")
    else:
        primary = f"http://{lan[0]}:{port}" if lan else local
        if tunnel_requested:
            print("\n  [!] Túnel no disponible. Se muestra el QR de la red local.")
            print("      Para instalar la PWA necesitas HTTPS: py serve.py --tunnel")
        else:
            print("\n  Escanea el QR para abrir en el celular.")
            print("  Para instalarla como app usa: py serve.py --tunnel")
    print()
    print_qr(primary)
    print(f"  {primary}")
    print("=" * 58)
    print("  Ctrl+C para detener el servidor.\n")


async def main_async(args: argparse.Namespace) -> None:
    port = pick_port(args.host, args.port)
    runtime["port"] = port
    if port != args.port:
        print(f"\n[!] El puerto {args.port} está ocupado; usando {port}.")
    config = uvicorn.Config(
        app,
        host=args.host,
        port=port,
        log_level="info",
        access_log=False,
        ws_ping_interval=25,
        ws_ping_timeout=60,
    )
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve())

    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.1)

    tunnel_proc: Optional[subprocess.Popen] = None
    tunnel_url: Optional[str] = None
    if args.tunnel:
        holder: dict = {"event": threading.Event()}
        tunnel_proc = start_tunnel(port, holder)
        if tunnel_proc:
            print("  Abriendo túnel HTTPS con cloudflared…")
            asyncio.create_task(adopt_tunnel(holder))
            tunnel_url = await wait_for_tunnel(holder)
            if tunnel_url:
                runtime["public_url"] = tunnel_url
                runtime["tunnel"] = True
            else:
                print("[!] cloudflared no devolvió una URL. Revisa la conexión.")

    print_banner(port, tunnel_url, args.tunnel)

    local_url = f"http://localhost:{port}"
    if args.open and not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(local_url)).start()

    try:
        await server_task
    except asyncio.CancelledError:
        pass
    finally:
        if tunnel_proc and tunnel_proc.poll() is None:
            tunnel_proc.terminate()
            try:
                tunnel_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tunnel_proc.kill()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Servidor de MovilChess")
    parser.add_argument("--host", default="0.0.0.0", help="Interfaz de escucha (por defecto 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Puerto (por defecto 8000)")
    parser.add_argument("--tunnel", action="store_true", help="Crear un túnel HTTPS con cloudflared")
    parser.add_argument("--open", action="store_true", help="Abrir el navegador automáticamente")
    parser.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args()


if __name__ == "__main__":
    try:
        asyncio.run(main_async(parse_args()))
    except KeyboardInterrupt:
        pass
