"""Pruebas de MovilChess (HTTP + WebSocket)."""
from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess  # noqa: E402

from backend.main import Game, app, manager, runtime  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_state():
    manager.clients.clear()
    manager.games.clear()
    manager.queue.clear()
    manager.rooms.clear()
    runtime["public_url"] = None
    runtime["tunnel"] = False
    yield
    manager.clients.clear()
    manager.games.clear()
    manager.queue.clear()
    manager.rooms.clear()


def hello(ws, cid: str, name: str = "Tester"):
    ws.send_json({"type": "hello", "clientId": cid, "name": name})
    return recv(ws, "welcome")


def recv(ws, kind: str, limit: int = 40):
    for _ in range(limit):
        message = ws.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"No llegó el mensaje {kind!r}")


def next_state(ws):
    return recv(ws, "state")


def start_quick_match(a, b):
    """Empareja a y b y devuelve sus estados iniciales."""
    a.send_json({"type": "quick_match"})
    recv(a, "queued")
    b.send_json({"type": "quick_match"})
    state_a = next_state(a)
    state_b = next_state(b)
    return state_a, state_b


def start_private_room(a, b):
    a.send_json({"type": "create_room"})
    queued = recv(a, "queued")
    code = queued["code"]
    b.send_json({"type": "join_room", "code": code})
    state_a = next_state(a)
    state_b = next_state(b)
    return code, state_a, state_b


class GamePair:
    def __init__(self, a, b, state_a, state_b):
        self.a, self.b = a, b
        if state_a["game"]["you"] == "white":
            self.white_ws, self.black_ws = a, b
            self.white_state, self.black_state = state_a, state_b
        else:
            self.white_ws, self.black_ws = b, a
            self.white_state, self.black_state = state_b, state_a
        self.moves = []

    def move(self, uci: str, expect_error: bool = False):
        sender = self.white_ws if len(self.moves) % 2 == 0 else self.black_ws
        sender.send_json({"type": "move", "uci": uci})
        if expect_error:
            return recv(sender, "error")
        state_a = next_state(self.a)
        state_b = next_state(self.b)
        self.moves.append(uci)
        self.white_state = state_a if state_a["game"]["you"] == "white" else state_b
        self.black_state = state_b if state_b["game"]["you"] == "black" else state_a
        return state_a, state_b

    @property
    def last_state(self):
        return self.white_state


# --------------------------------------------------------------------------- #
# HTTP / PWA
# --------------------------------------------------------------------------- #


def test_index_and_pwa_assets():
    page = client.get("/")
    assert page.status_code == 200
    assert "MovilChess" in page.text
    assert "/manifest.webmanifest" in page.text

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["start_url"] == "/?source=pwa"
    assert len(manifest.json()["icons"]) == 3

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert "service worker" in sw.text.lower()
    assert sw.headers.get("service-worker-allowed") == "/"

    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/pieces/wk.svg").status_code == 200
    assert client.get("/offline.html").status_code == 200


def test_config_and_qr():
    config = client.get("/api/config").json()
    assert config["version"]
    assert config["primaryUrl"].startswith("http")
    assert "lanUrls" in config
    assert config["installable"] in (True, False)

    qr = client.get("/api/qr.png", params={"url": "https://example.com/juego"})
    assert qr.status_code == 200
    assert qr.headers["content-type"] == "image/png"
    assert qr.content.startswith(b"\x89PNG")

    bad = client.get("/api/qr.png", params={"url": "javascript:alert(1)"})
    assert bad.status_code == 400


def test_health_and_stats():
    health = client.get("/healthz").json()
    assert health["status"] == "ok"
    stats = client.get("/api/stats").json()
    assert set(stats) == {"games", "players", "queue", "rooms"}


# --------------------------------------------------------------------------- #
# Emparejamiento
# --------------------------------------------------------------------------- #


def test_quick_match_and_legal_move():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "client-a", "Ana")
        hello(b, "client-b", "Beto")
        state_a, state_b = start_quick_match(a, b)

        game_a, game_b = state_a["game"], state_b["game"]
        assert game_a["id"] == game_b["id"]
        assert {game_a["you"], game_b["you"]} == {"white", "black"}
        assert game_a["phase"] == "playing"
        assert game_a["turn"] == "white"
        assert game_a["opponent"]["name"] in ("Ana", "Beto")

        pair = GamePair(a, b, state_a, state_b)
        white_game = pair.white_state["game"]
        assert "e2e4" in white_game["legal"]

        new_a, new_b = pair.move("e2e4")
        game = new_a["game"]
        assert game["moves"] == ["e4"]
        assert game["turn"] == "black"
        assert game["lastMove"]["to"] == "e4"
        assert game["moveCount"] == 1

        # Turno incorrecto
        pair.white_ws.send_json({"type": "move", "uci": "d2d4"})
        error = recv(pair.white_ws, "error")
        assert "turno" in error["message"].lower()

        # Movimiento ilegal en el turno correcto
        pair.black_ws.send_json({"type": "move", "uci": "e7e8"})
        error = recv(pair.black_ws, "error")
        assert "legal" in error["message"].lower() or "inválido" in error["message"].lower()


def test_room_join_and_invalid_code():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "room-a")
        hello(b, "room-b")

        code, state_a, state_b = start_private_room(a, b)
        assert len(code) == 5
        assert state_a["game"]["mode"] == "room"
        assert state_a["game"]["roomCode"] == code
        assert state_a["game"]["id"] == state_b["game"]["id"]

    with client.websocket_connect("/ws") as c:
        hello(c, "room-c")
        c.send_json({"type": "join_room", "code": "ZZZZZ"})
        error = recv(c, "error")
        assert "no existe" in error["message"].lower()


def test_checkmate_fools_mate():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "mate-a")
        hello(b, "mate-b")
        state_a, state_b = start_quick_match(a, b)
        pair = GamePair(a, b, state_a, state_b)

        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            pair.move(uci)

        final = pair.last_state["game"]
        assert final["phase"] == "finished"
        assert final["result"] == "black"
        assert final["reason"] == "checkmate"
        assert final["reasonLabel"] == "Jaque mate"
        assert final["inCheck"] is True


def test_resign_draw_and_rematch():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "re-a")
        hello(b, "re-b")
        state_a, state_b = start_quick_match(a, b)
        pair = GamePair(a, b, state_a, state_b)
        first_id = state_a["game"]["id"]
        first_a_color = state_a["game"]["you"]

        pair.white_ws.send_json({"type": "resign"})
        state_a = next_state(a)
        state_b = next_state(b)
        final = state_a["game"]
        assert final["phase"] == "finished"
        assert final["result"] == "black"
        assert final["reasonLabel"] == "Rendición"

        # Revancha: ambos aceptan y se intercambian los colores.
        pair.white_ws.send_json({"type": "rematch"})
        recv(pair.white_ws, "rematch_waiting")
        pair.black_ws.send_json({"type": "rematch"})
        new_a = next_state(a)
        new_b = next_state(b)
        new_game_a = new_a["game"]
        assert new_game_a["id"] != first_id
        assert new_game_a["mode"] == "rematch"
        assert new_game_a["you"] != first_a_color
        assert new_game_a["you"] in ("white", "black")


def test_draw_offer_and_accept():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "draw-a")
        hello(b, "draw-b")
        state_a, state_b = start_quick_match(a, b)
        pair = GamePair(a, b, state_a, state_b)

        pair.white_ws.send_json({"type": "draw_offer"})
        recv(pair.white_ws, "state")
        recv(pair.black_ws, "state")
        recv(pair.black_ws, "draw_offered")

        pair.black_ws.send_json({"type": "draw_accept"})
        final_state_a = next_state(a)
        final_state_b = next_state(b)
        final = final_state_a["game"] if final_state_a["game"]["you"] == "white" else final_state_b["game"]
        assert final["phase"] == "finished"
        assert final["result"] == "draw"
        assert final["reasonLabel"] == "Acuerdo mutuo"


def test_chat_is_broadcast():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "chat-a", "Ana")
        hello(b, "chat-b", "Beto")
        state_a, state_b = start_quick_match(a, b)
        pair = GamePair(a, b, state_a, state_b)

        pair.white_ws.send_json({"type": "chat", "text": "  Hola rival  "})
        msg_a = recv(a, "chat")["message"]
        msg_b = recv(b, "chat")["message"]
        assert msg_a["text"] == "Hola rival"
        assert msg_b["text"] == "Hola rival"
        assert msg_a["from"] == "white"


def test_reconnect_restores_game():
    with client.websocket_connect("/ws") as a:
        hello(a, "reconnect-a", "Ana")
        with client.websocket_connect("/ws") as b:
            hello(b, "reconnect-b", "Beto")
            state_a, state_b = start_quick_match(a, b)
            game_id = state_a["game"]["id"]
            assert state_a["game"]["you"] != state_b["game"]["you"]

            # Se cae Ana y vuelve con el mismo clientId.
            a.close()

        with client.websocket_connect("/ws") as again:
            hello(again, "reconnect-a", "Ana")
            resumed = next_state(again)
            assert resumed["event"] == "resume"
            assert resumed["game"]["id"] == game_id
            assert resumed["game"]["phase"] == "playing"


def test_leave_and_opponent_notified():
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a, "leave-a")
        hello(b, "leave-b")
        state_a, state_b = start_quick_match(a, b)
        pair = GamePair(a, b, state_a, state_b)

        pair.white_ws.send_json({"type": "leave"})
        recv(pair.white_ws, "left")
        # El rival recibe una partida terminada por abandono.
        for _ in range(40):
            message = pair.black_ws.receive_json()
            if message.get("type") == "state" and message["game"]["phase"] == "finished":
                assert message["game"]["reasonLabel"] == "Abandono"
                break
        else:
            raise AssertionError("El rival no recibió el fin de partida")


# --------------------------------------------------------------------------- #
# Contra la máquina
# --------------------------------------------------------------------------- #

def test_play_against_machine():
    with client.websocket_connect("/ws") as ws:
        hello(ws, "bot-player", "Ana")
        ws.send_json({"type": "play_bot", "level": "easy", "color": "white"})
        state = recv(ws, "state")
        game = state["game"]
        assert game["mode"] == "bot"
        assert game["bot"] is True
        assert game["you"] == "white"
        assert game["opponent"]["name"].startswith("Máquina")
        assert game["opponent"]["connected"] is True
        assert game["phase"] == "playing"

        # Al mover el humano, la máquina responde sola.
        ws.send_json({"type": "move", "uci": "e2e4"})
        for _ in range(80):
            message = ws.receive_json()
            if message.get("type") == "state" and message["game"]["moveCount"] >= 2:
                final = message["game"]
                assert final["moves"][0] == "e4"
                assert final["turn"] == "white"
                assert len(final["moves"]) == 2
                break
        else:
            raise AssertionError("La máquina no respondió a la jugada")


def test_bot_rematch_swaps_colors():
    with client.websocket_connect("/ws") as ws:
        hello(ws, "bot-rematch", "Ana")
        ws.send_json({"type": "play_bot", "level": "easy", "color": "white"})
        first = recv(ws, "state")["game"]
        assert first["you"] == "white"

        ws.send_json({"type": "resign"})
        over = recv(ws, "state")["game"]
        assert over["phase"] == "finished"
        assert over["result"] == "black"

        ws.send_json({"type": "rematch"})
        again = recv(ws, "state")["game"]
        assert again["id"] != first["id"]
        assert again["mode"] == "bot"
        assert again["you"] == "black"


# --------------------------------------------------------------------------- #
# Reglas especiales
# --------------------------------------------------------------------------- #

def make_game(fen: str) -> Game:
    game = Game(id="test", white_id="w", black_id="b", white_name="Blancas", black_name="Negras")
    game.board = chess.Board(fen)
    return game


def test_castling_moves_king_and_rook():
    game = make_game("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    game.apply_move("white", "e1g1")
    assert game.board.piece_at(chess.G1).symbol() == "K"
    assert game.board.piece_at(chess.F1).symbol() == "R"
    assert game.last_move["san"] == "O-O"
    assert game.board.piece_at(chess.H1) is None


def test_en_passant_captures_pawn():
    game = make_game("8/8/8/3pP3/8/8/8/4K2k w - d6 0 1")
    game.apply_move("white", "e5d6")
    assert game.board.piece_at(chess.D5) is None
    assert game.board.piece_at(chess.D6).symbol() == "P"
    assert game.captured["white"] == ["p"]


def test_promotion_creates_queen():
    game = make_game("8/P7/8/8/8/8/8/4K2k w - - 0 1")
    game.apply_move("white", "a7a8q")
    assert game.board.piece_at(chess.A8).symbol() == "Q"
    assert game.last_move["promotion"] is True
