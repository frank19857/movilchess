"""MovilChess — servidor de ajedrez online.

FastAPI + WebSockets + python-chess.
- Emparejamiento rápido y salas privadas con código.
- Reglas completas (enroque, al paso, promoción, jaque mate, tablas).
- Reconexión durante la partida y revancha.
- PWA instalable + código QR (incluye túnel HTTPS opcional).
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import random
import re
import socket
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import chess
import qrcode
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

try:  # Al ejecutar como paquete (uvicorn backend.main:app)
    from backend.bot import choose_move as bot_choose_move
    from backend.bot import evaluate as bot_evaluate
    from backend.bot import level_label as bot_level_label
except ImportError:  # Al ejecutar backend/main.py directamente
    from bot import choose_move as bot_choose_move
    from bot import evaluate as bot_evaluate
    from bot import level_label as bot_level_label

# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "frontend" / "static"
INDEX_FILE = BASE_DIR / "frontend" / "index.html"

VERSION = "1.2.0"
ABANDON_GRACE_SECONDS = 60
MAX_NAME_LEN = 16
MAX_CHAT_LEN = 200
ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
BOT_LEVELS = ("easy", "normal", "hard")

# La URL pública se rellena cuando se ejecuta `serve.py --tunnel`.
runtime: Dict[str, Any] = {
    "public_url": (os.getenv("PUBLIC_URL") or "").rstrip("/") or None,
    "tunnel": False,
    "port": int(os.getenv("PORT", "8000")),
}

app = FastAPI(title="MovilChess", version=VERSION, docs_url=None, redoc_url=None)
# La app Android carga desde https://localhost y llama a este servidor:
# sin CORS, el WebView bloquearía /api/config y /api/stats.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

REASON_LABELS = {
    "checkmate": "Jaque mate",
    "stalemate": "Rey ahogado",
    "insufficient_material": "Material insuficiente",
    "seventyfive_moves": "Regla de los 75 movimientos",
    "fivefold_repetition": "Repetición de posición",
    "abandonment": "Abandono",
    "resignation": "Rendición",
    "agreement": "Acuerdo mutuo",
}


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #

def clean_name(value: Any, fallback: str = "Jugador") -> str:
    text = re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()
    text = re.sub(r"\s+", " ", text)
    return (text[:MAX_NAME_LEN] or fallback)


def clean_client_id(value: Any) -> str:
    text = re.sub(r"[^a-zA-Z0-9_-]", "", str(value or ""))[:64]
    return text or uuid.uuid4().hex


def local_ipv4_addresses() -> List[str]:
    """IPv4 de la LAN, priorizando la ruta real y rangos domésticos."""
    primary: Optional[str] = None
    found: set[str] = set()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            primary = sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass

    def score(ip: str) -> tuple:
        if ip.startswith("192.168."):
            group = 0
        elif ip.startswith("10."):
            group = 1
        elif ip.startswith("172."):
            group = 2
        else:
            group = 3
        return (group, ip)

    candidates = sorted(
        (ip for ip in found
         if not ip.startswith("127.") and not ip.startswith("169.254.")),
        key=score,
    )
    if primary and not primary.startswith(("127.", "169.254.")):
        candidates = [primary] + [ip for ip in candidates if ip != primary]
    return candidates


def public_base_url() -> Optional[str]:
    return runtime.get("public_url") or None


def base_url_for(request: Request) -> str:
    """URL que debe abrir el móvil al escanear el QR."""
    override = public_base_url()
    if override:
        return override

    host = request.url.hostname or "localhost"
    port = request.url.port
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    forwarded_host = request.headers.get("x-forwarded-host")
    netloc = forwarded_host or request.url.netloc

    # Si ya se accedió por una IP de la LAN (o dominio), respetar esa URL.
    if host not in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return f"{scheme}://{netloc}"

    # En localhost, el QR debe apuntar a la IP de la LAN para el celular.
    lan = local_ipv4_addresses()
    if lan:
        if port is None:
            port = 443 if scheme == "https" else 80
        return f"http://{lan[0]}:{port}"
    return f"{scheme}://{netloc}"


# --------------------------------------------------------------------------- #
# Modelos
# --------------------------------------------------------------------------- #

class GameError(Exception):
    """Error de juego que se devuelve al cliente como mensaje legible."""


@dataclass
class Client:
    id: str
    ws: Optional[WebSocket] = None
    name: str = "Jugador"
    game_id: Optional[str] = None
    color: Optional[str] = None
    connected: bool = True
    last_seen: float = field(default_factory=time.time)


@dataclass
class Game:
    id: str
    white_id: str
    black_id: str
    white_name: str
    black_name: str
    mode: str = "quick"
    room_code: Optional[str] = None
    board: chess.Board = field(default_factory=chess.Board)
    phase: str = "playing"  # playing | finished
    result: Optional[str] = None  # white | black | draw
    reason: Optional[str] = None
    moves_san: List[str] = field(default_factory=list)
    last_move: Optional[dict] = None
    draw_offer: Optional[str] = None
    chat: deque = field(default_factory=lambda: deque(maxlen=80))
    rematch: set[str] = field(default_factory=set)
    connected: Dict[str, bool] = field(default_factory=lambda: {"white": True, "black": True})
    captured: Dict[str, List[str]] = field(default_factory=lambda: {"white": [], "black": []})
    started_at: float = field(default_factory=time.time)
    abandon_tasks: Dict[str, asyncio.Task] = field(default_factory=dict)
    bot: bool = False
    bot_level: Optional[str] = None
    bot_color: Optional[str] = None
    bot_task: Optional[asyncio.Task] = None

    # -- helpers ----------------------------------------------------------- #
    def id_of(self, color: str) -> str:
        return self.white_id if color == "white" else self.black_id

    def name_of(self, color: str) -> str:
        return self.white_name if color == "white" else self.black_name

    def color_of(self, client_id: str) -> Optional[str]:
        if client_id == self.white_id:
            return "white"
        if client_id == self.black_id:
            return "black"
        return None

    def opponent_color(self, color: str) -> str:
        return "black" if color == "white" else "white"

    def view(self, color: str) -> dict:
        is_turn = self.board.turn == (color == "white")
        legal: List[str] = []
        if self.phase == "playing" and is_turn:
            legal = [move.uci() for move in self.board.legal_moves]

        check_square = None
        if self.board.is_check():
            king = self.board.king(self.board.turn)
            if king is not None:
                check_square = chess.square_name(king)

        opponent = self.opponent_color(color)
        return {
            "id": self.id,
            "mode": self.mode,
            "roomCode": self.room_code,
            "bot": self.bot,
            "botLevel": self.bot_level,
            "fen": self.board.fen(),
            "you": color,
            "turn": "white" if self.board.turn else "black",
            "phase": self.phase,
            "result": self.result,
            "reason": self.reason,
            "reasonLabel": REASON_LABELS.get(self.reason or "", self.reason or ""),
            "legal": legal,
            "lastMove": self.last_move,
            "moves": list(self.moves_san),
            "moveCount": len(self.moves_san),
            "check": check_square,
            "inCheck": self.board.is_check(),
            "captured": self.captured,
            "drawOffer": self.draw_offer,
            "opponent": {
                "color": opponent,
                "name": self.name_of(opponent),
                "connected": self.connected[opponent],
            },
            "me": {
                "color": color,
                "name": self.name_of(color),
                "connected": self.connected[color],
            },
            "chat": list(self.chat),
            "canRematch": self.phase == "finished",
        }

    # -- acciones ---------------------------------------------------------- #
    def apply_move(self, color: str, uci: str) -> None:
        if self.phase != "playing":
            raise GameError("La partida ya terminó.")
        if self.board.turn != (color == "white"):
            raise GameError("No es tu turno.")
        try:
            move = chess.Move.from_uci(str(uci))
        except (ValueError, TypeError):
            raise GameError("Movimiento inválido.") from None
        if move not in self.board.legal_moves:
            raise GameError("Ese movimiento no es legal.")

        san = self.board.san(move)
        captured = self.board.is_capture(move)
        captured_piece = None
        if captured:
            if self.board.is_en_passant(move):
                captured_piece = "p"
            else:
                target = self.board.piece_at(move.to_square)
                if target:
                    captured_piece = target.symbol().lower()
        self.board.push(move)
        if captured_piece:
            self.captured[color].append(captured_piece)
        self.moves_san.append(san)
        self.last_move = {
            "from": chess.square_name(move.from_square),
            "to": chess.square_name(move.to_square),
            "san": san,
            "capture": captured,
            "promotion": move.promotion is not None,
        }
        self.draw_offer = None
        self._finish_if_over()

    def _finish_if_over(self) -> None:
        outcome = self.board.outcome(claim_draw=False)
        if outcome is None:
            return
        if outcome.winner is None:
            self.finish("draw", outcome.termination.name.lower())
        else:
            self.finish("white" if outcome.winner else "black", outcome.termination.name.lower())

    def finish(self, result: str, reason: str) -> None:
        if self.phase == "finished":
            return
        self.phase = "finished"
        self.result = result
        self.reason = reason
        current = asyncio.current_task()
        for task in self.abandon_tasks.values():
            if task is not current:
                task.cancel()
        self.abandon_tasks.clear()
        if self.bot_task and self.bot_task is not current and not self.bot_task.done():
            self.bot_task.cancel()


# --------------------------------------------------------------------------- #
# Gestor de partidas
# --------------------------------------------------------------------------- #

class GameManager:
    def __init__(self) -> None:
        self.clients: Dict[str, Client] = {}
        self.games: Dict[str, Game] = {}
        self.queue: List[str] = []
        self.rooms: Dict[str, str] = {}
        self.lock = asyncio.Lock()

    # -- infraestructura --------------------------------------------------- #
    @staticmethod
    async def send(client: Client, payload: dict) -> None:
        if not client.ws:
            return
        try:
            await client.ws.send_text(json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass

    async def broadcast_game(self, game: Game, payload: dict) -> None:
        for color in ("white", "black"):
            client = self.clients.get(game.id_of(color))
            if client:
                await self.send(client, payload)

    async def send_state(self, game: Game, event: str = "update") -> None:
        for color in ("white", "black"):
            client = self.clients.get(game.id_of(color))
            if client:
                await self.send(client, {
                    "type": "state",
                    "event": event,
                    "game": game.view(color),
                })

    async def send_error(self, client: Client, message: str) -> None:
        await self.send(client, {"type": "error", "message": message})

    # -- presencia (quién está conectado) ---------------------------------- #
    def presence(self) -> List[dict]:
        """Jugadores conectados ahora mismo, con su estado."""
        players: List[dict] = []
        for client in self.clients.values():
            if not client.connected:
                continue
            if client.game_id and client.game_id in self.games:
                status = "playing"
            elif client.id in self.queue:
                status = "waiting"
            else:
                status = "idle"
            players.append({
                "id": client.id,
                "name": client.name,
                "status": status,
            })
        players.sort(key=lambda p: (p["status"] != "playing", p["name"].lower()))
        return players

    async def broadcast_presence(self) -> None:
        players = self.presence()
        payload = {"type": "presence", "players": players, "count": len(players)}
        for client in list(self.clients.values()):
            if client.connected:
                await self.send(client, payload)

    def new_room_code(self) -> str:
        for _ in range(50):
            code = "".join(random.choice(ROOM_ALPHABET) for _ in range(5))
            if code not in self.rooms:
                return code
        raise GameError("No se pudo crear la sala. Inténtalo de nuevo.")

    # -- conexión ---------------------------------------------------------- #
    async def hello(self, ws: WebSocket, client_id: Any, name: Any) -> Client:
        cid = clean_client_id(client_id)
        display = clean_name(name, f"Jugador{random.randint(1000, 9999)}")

        client = self.clients.get(cid)
        if client is None:
            client = Client(id=cid, name=display)
            self.clients[cid] = client
        else:
            # Reconexión: cerrar el socket anterior si sigue abierto.
            old = client.ws
            if old is not None and old is not ws:
                try:
                    await old.close(code=4001)
                except Exception:
                    pass
            client.name = display

        client.ws = ws
        client.connected = True
        client.last_seen = time.time()

        await self.send(client, {
            "type": "welcome",
            "clientId": cid,
            "name": client.name,
            "version": VERSION,
        })

        if client.game_id:
            game = self.games.get(client.game_id)
            if game:
                color = game.color_of(cid)
                if color:
                    if color == "white":
                        game.white_name = client.name
                    else:
                        game.black_name = client.name
                    was_offline = not game.connected[color]
                    game.connected[color] = True
                    task = game.abandon_tasks.pop(color, None)
                    if task:
                        task.cancel()
                    await self.send_state(game, "resume")
                    if game.bot:
                        self.schedule_bot_move(game)
                    if was_offline:
                        opponent = self.clients.get(game.id_of(game.opponent_color(color)))
                        if opponent:
                            await self.send(opponent, {
                                "type": "opponent_status",
                                "connected": True,
                            })
            else:
                client.game_id = None
                client.color = None
        await self.broadcast_presence()
        return client

    def disconnect(self, ws: WebSocket) -> None:
        client = next((c for c in self.clients.values() if c.ws is ws), None)
        if client is None:
            return
        # Si ya se reconectó con otro socket, ignorar este cierre.
        if client.ws is not ws:
            return
        client.ws = None
        client.connected = False
        client.last_seen = time.time()

        if client.id in self.queue:
            self.queue.remove(client.id)

        for code, host_id in list(self.rooms.items()):
            if host_id == client.id:
                del self.rooms[code]

        if client.game_id:
            game = self.games.get(client.game_id)
            color = game.color_of(client.id) if game else None
            if game and color:
                game.connected[color] = False
                if game.phase == "playing":
                    self._schedule_abandon(game, color)
                asyncio.create_task(self._notify_opponent_disconnected(game, color))

        asyncio.create_task(self.broadcast_presence())

    async def _notify_opponent_disconnected(self, game: Game, color: str) -> None:
        opponent = self.clients.get(game.id_of(game.opponent_color(color)))
        if opponent:
            await self.send(opponent, {"type": "opponent_status", "connected": False})

    def _schedule_abandon(self, game: Game, color: str) -> None:
        old_task = game.abandon_tasks.pop(color, None)
        if old_task:
            old_task.cancel()
        game.abandon_tasks[color] = asyncio.create_task(self._abandon_after(game, color))

    async def _abandon_after(self, game: Game, color: str) -> None:
        try:
            await asyncio.sleep(ABANDON_GRACE_SECONDS)
        except asyncio.CancelledError:
            return
        if game.phase != "playing":
            return
        client = self.clients.get(game.id_of(color))
        if client and client.connected:
            return
        winner = game.opponent_color(color)
        game.finish(winner, "abandonment")
        await self.send_state(game, "gameover")

    # -- mensajes ---------------------------------------------------------- #
    async def handle(self, client: Client, data: dict) -> None:
        kind = data.get("type")

        if kind == "ping":
            await self.send(client, {"type": "pong", "t": data.get("t")})
            return

        if kind == "set_name":
            client.name = clean_name(data.get("name"), client.name)
            game = self.games.get(client.game_id or "")
            if game:
                color = game.color_of(client.id)
                if color:
                    if color == "white":
                        game.white_name = client.name
                    else:
                        game.black_name = client.name
                    await self.send_state(game, "names")
            await self.send(client, {"type": "name_updated", "name": client.name})
            await self.broadcast_presence()
            return

        presence_changed = True
        if kind in ("quick_match", "find_game"):
            await self.quick_match(client)
        elif kind == "create_room":
            await self.create_room(client)
        elif kind == "join_room":
            await self.join_room(client, data.get("code"))
        elif kind == "play_bot":
            await self.play_bot(client, data)
        elif kind == "cancel_queue":
            await self.cancel_queue(client)
        elif kind == "move":
            presence_changed = False
            await self.handle_move(client, data)
        elif kind == "resign":
            presence_changed = False
            await self.handle_resign(client)
        elif kind == "draw_offer":
            presence_changed = False
            await self.handle_draw_offer(client)
        elif kind == "draw_accept":
            presence_changed = False
            await self.handle_draw_response(client, True)
        elif kind == "draw_decline":
            presence_changed = False
            await self.handle_draw_response(client, False)
        elif kind == "chat":
            presence_changed = False
            await self.handle_chat(client, data)
        elif kind == "rematch":
            presence_changed = False
            await self.handle_rematch(client)
        elif kind == "leave":
            await self.leave_game(client)
        else:
            presence_changed = False
            await self.send_error(client, "Acción desconocida.")

        if presence_changed:
            await self.broadcast_presence()

    # -- emparejamiento ---------------------------------------------------- #
    def _active(self, client_id: str) -> bool:
        client = self.clients.get(client_id)
        return bool(client and client.connected and not client.game_id)

    async def quick_match(self, client: Client) -> None:
        if client.game_id:
            game = self.games.get(client.game_id)
            if game:
                await self.send_state(game, "resume")
                return

        # Limpiar cola de clientes que ya no están disponibles.
        self.queue = [cid for cid in self.queue if self._active(cid) and cid != client.id]

        opponent_id = next((cid for cid in self.queue if cid != client.id), None)
        if opponent_id:
            self.queue.remove(opponent_id)
            await self.create_game(opponent_id, client.id, mode="quick")
        else:
            self.queue.append(client.id)
            await self.send(client, {
                "type": "queued",
                "mode": "quick",
                "message": "Buscando rival…",
            })

    # -- contra la máquina -------------------------------------------------- #
    async def play_bot(self, client: Client, data: dict) -> None:
        """Inicia una partida contra la máquina (sin rival humano)."""
        if client.game_id:
            game = self.games.get(client.game_id)
            if game:
                await self.send_state(game, "resume")
                return
            client.game_id = None
            client.color = None

        if client.id in self.queue:
            self.queue.remove(client.id)
        for code, host_id in list(self.rooms.items()):
            if host_id == client.id:
                del self.rooms[code]

        level = str(data.get("level") or "normal").lower()
        if level not in BOT_LEVELS:
            level = "normal"
        color = data.get("color")
        if color not in ("white", "black"):
            color = random.choice(("white", "black"))
        await self.create_bot_game(client, level, color)

    async def create_bot_game(self, client: Client, level: str, player_color: str) -> Game:
        game_id = uuid.uuid4().hex[:8]
        bot_id = f"bot-{game_id}"
        bot_color = "black" if player_color == "white" else "white"
        bot_name = f"Máquina ({bot_level_label(level)})"

        if player_color == "white":
            white_id, white_name, black_id, black_name = client.id, client.name, bot_id, bot_name
        else:
            white_id, white_name, black_id, black_name = bot_id, bot_name, client.id, client.name

        game = Game(
            id=game_id,
            white_id=white_id,
            black_id=black_id,
            white_name=white_name,
            black_name=black_name,
            mode="bot",
            bot=True,
            bot_level=level,
            bot_color=bot_color,
        )
        self.games[game.id] = game
        client.game_id, client.color = game.id, player_color

        await self.send_state(game, "start")
        self.schedule_bot_move(game)
        return game

    def schedule_bot_move(self, game: Game) -> None:
        """Programa la jugada de la máquina si le toca mover."""
        if not game.bot or game.phase != "playing":
            return
        if game.board.turn != (game.bot_color == "white"):
            return
        if game.bot_task and not game.bot_task.done():
            game.bot_task.cancel()
        game.bot_task = asyncio.create_task(self._bot_play(game))

    async def _bot_play(self, game: Game) -> None:
        try:
            # Pequeña pausa: se siente como un rival pensando y deja ver el
            # último movimiento antes de la respuesta.
            await asyncio.sleep(0.45 + random.random() * 0.55)
            if self.games.get(game.id) is not game or game.phase != "playing":
                return
            if not game.bot or game.board.turn != (game.bot_color == "white"):
                return

            move = await asyncio.to_thread(
                bot_choose_move,
                game.board.copy(stack=False),
                game.bot_level or "normal",
            )
            if move is None:
                return
            if self.games.get(game.id) is not game or game.phase != "playing":
                return
            if game.board.turn != (game.bot_color == "white"):
                return

            game.apply_move(game.bot_color, move.uci())
            await self.send_state(game, "move" if game.phase == "playing" else "gameover")
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def create_room(self, client: Client) -> None:
        if client.game_id:
            await self.send_error(client, "Ya estás en una partida.")
            return
        if client.id in self.queue:
            self.queue.remove(client.id)
        # Una sala por cliente.
        for code, host_id in list(self.rooms.items()):
            if host_id == client.id:
                del self.rooms[code]
        code = self.new_room_code()
        self.rooms[code] = client.id
        await self.send(client, {
            "type": "queued",
            "mode": "room",
            "code": code,
            "message": "Comparte el código con tu amigo.",
        })

    async def join_room(self, client: Client, raw_code: Any) -> None:
        if client.game_id:
            await self.send_error(client, "Ya estás en una partida.")
            return
        code = re.sub(r"[^A-Z0-9]", "", str(raw_code or "").upper())[:5]
        host_id = self.rooms.get(code)
        if not host_id:
            await self.send_error(client, "La sala no existe o ya está llena.")
            return
        if host_id == client.id:
            await self.send_error(client, "No puedes unirte a tu propia sala.")
            return
        host = self.clients.get(host_id)
        if not host or host.game_id:
            self.rooms.pop(code, None)
            await self.send_error(client, "La sala ya no está disponible.")
            return

        self.rooms.pop(code, None)
        if client.id in self.queue:
            self.queue.remove(client.id)
        await self.create_game(host_id, client.id, mode="room", room_code=code)

    async def cancel_queue(self, client: Client) -> None:
        if client.id in self.queue:
            self.queue.remove(client.id)
        for code, host_id in list(self.rooms.items()):
            if host_id == client.id:
                del self.rooms[code]
        await self.send(client, {"type": "queue_cancelled"})

    async def create_game(
        self,
        first_id: str,
        second_id: str,
        mode: str = "quick",
        room_code: Optional[str] = None,
        fixed_white: Optional[str] = None,
    ) -> Game:
        players = [first_id, second_id]
        if fixed_white and fixed_white in players:
            white_id = fixed_white
            black_id = second_id if fixed_white == first_id else first_id
        else:
            random.shuffle(players)
            white_id, black_id = players
        white = self.clients.get(white_id)
        black = self.clients.get(black_id)
        if not white or not black:
            raise GameError("Jugador no disponible.")

        for cid in (white_id, black_id):
            if cid in self.queue:
                self.queue.remove(cid)

        game = Game(
            id=uuid.uuid4().hex[:8],
            white_id=white_id,
            black_id=black_id,
            white_name=white.name,
            black_name=black.name,
            mode=mode,
            room_code=room_code,
        )
        self.games[game.id] = game

        white.game_id, white.color = game.id, "white"
        black.game_id, black.color = game.id, "black"

        await self.send_state(game, "start")
        return game

    # -- partida ----------------------------------------------------------- #
    def _game_for(self, client: Client, require_playing: bool = True) -> Game:
        game = self.games.get(client.game_id or "")
        if not game:
            raise GameError("No estás en una partida.")
        if require_playing and game.phase != "playing":
            raise GameError("La partida ya terminó.")
        return game

    async def handle_move(self, client: Client, data: dict) -> None:
        try:
            game = self._game_for(client)
            color = game.color_of(client.id)
            if not color:
                raise GameError("No perteneces a esta partida.")
            uci = data.get("uci")
            if not uci:
                source, target = data.get("from"), data.get("to")
                if not source or not target:
                    raise GameError("Movimiento incompleto.")
                uci = f"{source}{target}"
                promotion = data.get("promotion")
                if promotion:
                    uci += str(promotion)[0].lower()
            game.apply_move(color, str(uci))
            await self.send_state(game, "move" if game.phase == "playing" else "gameover")
            if game.bot and game.phase == "playing":
                self.schedule_bot_move(game)
        except GameError as exc:
            await self.send_error(client, str(exc))

    async def handle_resign(self, client: Client) -> None:
        try:
            game = self._game_for(client)
        except GameError as exc:
            await self.send_error(client, str(exc))
            return
        color = game.color_of(client.id)
        if not color:
            return
        game.finish(game.opponent_color(color), "resignation")
        await self.send_state(game, "gameover")

    async def handle_draw_offer(self, client: Client) -> None:
        try:
            game = self._game_for(client)
        except GameError as exc:
            await self.send_error(client, str(exc))
            return
        color = game.color_of(client.id)
        if not color:
            return
        if game.draw_offer == color:
            return
        game.draw_offer = color
        await self.send_state(game, "draw_offer")
        if game.bot:
            asyncio.create_task(self._bot_draw_response(game, color))
            return
        opponent = self.clients.get(game.id_of(game.opponent_color(color)))
        if opponent:
            await self.send(opponent, {"type": "draw_offered", "from": color})

    async def _bot_draw_response(self, game: Game, player_color: str) -> None:
        """La máquina acepta tablas solo si va perdiendo claramente."""
        try:
            await asyncio.sleep(0.85)
            if self.games.get(game.id) is not game or game.phase != "playing":
                return
            if game.draw_offer != player_color:
                return
            score = bot_evaluate(game.board.copy(stack=False))
            bot_score = score if game.board.turn == (game.bot_color == "white") else -score
            if bot_score <= -150:
                game.finish("draw", "agreement")
                await self.send_state(game, "gameover")
            else:
                game.draw_offer = None
                await self.send_state(game, "draw_declined")
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def handle_draw_response(self, client: Client, accept: bool) -> None:
        try:
            game = self._game_for(client)
        except GameError as exc:
            await self.send_error(client, str(exc))
            return
        color = game.color_of(client.id)
        if not color:
            return
        if game.draw_offer is None:
            await self.send_error(client, "No hay ninguna oferta de tablas.")
            return
        if game.draw_offer == color:
            await self.send_error(client, "Tú hiciste la oferta.")
            return
        if accept:
            game.finish("draw", "agreement")
            await self.send_state(game, "gameover")
        else:
            game.draw_offer = None
            await self.send_state(game, "draw_declined")

    async def handle_chat(self, client: Client, data: dict) -> None:
        game = self.games.get(client.game_id or "")
        if not game:
            return
        color = game.color_of(client.id)
        if not color:
            return
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(data.get("text") or "")).strip()[:MAX_CHAT_LEN]
        if not text:
            return
        message = {
            "from": color,
            "name": game.name_of(color),
            "text": text,
            "ts": int(time.time() * 1000),
        }
        game.chat.append(message)
        await self.broadcast_game(game, {"type": "chat", "message": message})

    async def handle_rematch(self, client: Client) -> None:
        game = self.games.get(client.game_id or "")
        if not game or game.phase != "finished":
            await self.send_error(client, "La revancha no está disponible.")
            return
        color = game.color_of(client.id)
        if not color:
            return
        if game.bot:
            # Revancha inmediata: cambia de color y empieza otra partida.
            level = game.bot_level or "normal"
            game.rematch.add(color)
            if game.bot_task and not game.bot_task.done():
                game.bot_task.cancel()
            self.games.pop(game.id, None)
            client.game_id = None
            client.color = None
            try:
                await self.create_bot_game(client, level, game.opponent_color(color))
            except GameError as exc:
                await self.send_error(client, str(exc))
            return
        game.rematch.add(color)

        if len(game.rematch) < 2:
            opponent = self.clients.get(game.id_of(game.opponent_color(color)))
            if opponent:
                await self.send(opponent, {"type": "rematch_offered"})
            await self.send(client, {"type": "rematch_waiting"})
            return

        # Ambos aceptaron: nueva partida con colores invertidos.
        white_id, black_id = game.black_id, game.white_id
        old_id = game.id
        for cid in (white_id, black_id):
            c = self.clients.get(cid)
            if c:
                c.game_id = None
                c.color = None
        try:
            new_game = await self.create_game(
                white_id, black_id, mode="rematch", fixed_white=white_id
            )
        except GameError as exc:
            await self.send_error(client, str(exc))
            return
        self.games.pop(old_id, None)
        await self.send_state(new_game, "start")

    async def leave_game(self, client: Client) -> None:
        game = self.games.get(client.game_id or "")
        if game:
            color = game.color_of(client.id)
            if color:
                game.connected[color] = False
                if game.phase == "playing":
                    game.finish(game.opponent_color(color), "abandonment")
                    await self.send_state(game, "gameover")
                opponent = self.clients.get(game.id_of(game.opponent_color(color)))
                if opponent:
                    await self.send(opponent, {"type": "opponent_left"})
            task = game.abandon_tasks.pop(color, None) if color else None
            if task:
                task.cancel()
            if game.bot_task and not game.bot_task.done():
                game.bot_task.cancel()

        old_game_id = client.game_id
        client.game_id = None
        client.color = None
        if client.id in self.queue:
            self.queue.remove(client.id)

        await self.send(client, {"type": "left"})

        # Si nadie sigue en la partida, eliminarla.
        if old_game_id and old_game_id in self.games:
            game = self.games[old_game_id]
            if all(not self.clients.get(game.id_of(c)) or self.clients[game.id_of(c)].game_id != old_game_id
                   for c in ("white", "black")):
                self.games.pop(old_game_id, None)


manager = GameManager()


# --------------------------------------------------------------------------- #
# Rutas HTTP
# --------------------------------------------------------------------------- #

@app.get("/")
async def index() -> FileResponse:
    return FileResponse(INDEX_FILE, headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
async def manifest() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js")
async def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/offline.html")
async def offline() -> FileResponse:
    return FileResponse(STATIC_DIR / "offline.html", media_type="text/html")


@app.get("/favicon.ico")
async def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "icons" / "favicon-32.png", media_type="image/png")


@app.get("/api/config")
async def api_config(request: Request) -> dict:
    port = runtime.get("port") or request.url.port
    if port is None:
        port = 443 if request.url.scheme == "https" else 80
    lan_urls = [f"http://{ip}:{port}" for ip in local_ipv4_addresses()]
    primary = base_url_for(request)
    return {
        "version": VERSION,
        "primaryUrl": primary,
        "lanUrls": lan_urls,
        "publicUrl": public_base_url(),
        "tunnel": bool(runtime.get("tunnel")),
        "secure": primary.startswith("https://"),
        "installable": primary.startswith("https://")
        or primary.startswith("http://localhost")
        or primary.startswith("http://127.0.0.1")
        or primary.startswith("http://[::1]"),
    }


@app.get("/api/qr.png")
async def api_qr(request: Request, url: str = "") -> Response:
    target = url.strip() or base_url_for(request)
    if not target.startswith(("http://", "https://")) or len(target) > 500:
        return JSONResponse({"error": "URL inválida"}, status_code=400)

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr.add_data(target)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#0b1220", back_color="#ffffff").convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return Response(
        content=buffer.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@app.get("/api/stats")
async def api_stats() -> dict:
    active = sum(1 for game in manager.games.values() if game.phase == "playing")
    return {
        "games": active,
        "players": sum(1 for c in manager.clients.values() if c.connected),
        "queue": len(manager.queue),
        "rooms": len(manager.rooms),
    }


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "version": VERSION}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    client: Optional[Client] = None
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(data, dict):
                continue

            if data.get("type") == "hello":
                client = await manager.hello(
                    websocket,
                    data.get("clientId"),
                    data.get("name"),
                )
            elif client is None:
                try:
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        "message": "Primero debes enviar hello.",
                    }))
                except Exception:
                    break
            else:
                await manager.handle(client, data)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
