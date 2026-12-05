"""Motor de ajedrez para el modo «jugar contra la máquina».

Es un buscador negamax con poda alfa-beta, ordenación de movimientos y una
búsqueda de capturas al final (quiescence) para no regalar piezas por el
efecto horizonte. No pretende ser un motor de torneo: solo dar una partida
entretenida sin necesidad de otro jugador conectado.

Niveles:
    easy   → profundidad 1 y bastantes jugadas al azar (fácil de ganar).
    normal → profundidad 2, juega con soltura.
    hard   → profundidad 3 con más tiempo de cálculo.
"""
from __future__ import annotations

import random
import time
from typing import Dict, List, Optional, Tuple

import chess

INF = 10**9
MATE = 100_000

PIECE_VALUE = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

# Tablas desde el punto de vista de las blancas, ordenadas de la fila 8 a la 1.
PAWN_TABLE = [
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
]

KNIGHT_TABLE = [
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
]

BISHOP_TABLE = [
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
]

ROOK_TABLE = [
    0, 0, 0, 0, 0, 0, 0, 0,
    5, 10, 10, 10, 10, 10, 10, 5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    0, 0, 0, 5, 5, 0, 0, 0,
]

QUEEN_TABLE = [
    -20, -10, -10, -5, -5, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 5, 5, 5, 0, -10,
    -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, -5,
    -10, 5, 5, 5, 5, 5, 0, -10,
    -10, 0, 5, 0, 0, 0, 0, -10,
    -20, -10, -10, -5, -5, -10, -10, -20,
]

KING_MIDDLE_TABLE = [
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
]

KING_END_TABLE = [
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10, 0, 0, -10, -20, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -30, 0, 0, 0, 0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50,
]

TABLES = {
    chess.PAWN: PAWN_TABLE,
    chess.KNIGHT: KNIGHT_TABLE,
    chess.BISHOP: BISHOP_TABLE,
    chess.ROOK: ROOK_TABLE,
    chess.QUEEN: QUEEN_TABLE,
}

LEVELS = {
    "easy": {"depth": 1, "budget": 0.25, "blunder": 0.30, "label": "Fácil"},
    "normal": {"depth": 2, "budget": 1.20, "blunder": 0.02, "label": "Normal"},
    "hard": {"depth": 3, "budget": 3.00, "blunder": 0.0, "label": "Difícil"},
}


class _Abort(Exception):
    """Se agotó el tiempo de búsqueda."""


def level_label(level: str) -> str:
    return LEVELS.get(level, LEVELS["normal"])["label"]


def _is_endgame(board: chess.Board) -> bool:
    """Sin damas, o con muy poco material: el rey debe salir a pelear."""
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(board.pieces(chess.QUEEN, chess.BLACK))
    if queens == 0:
        return True
    material = 0
    for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        material += len(board.pieces(piece_type, chess.WHITE)) * PIECE_VALUE[piece_type]
        material += len(board.pieces(piece_type, chess.BLACK)) * PIECE_VALUE[piece_type]
    return material <= 1500


def evaluate(board: chess.Board) -> int:
    """Valoración desde el punto de vista del bando que mueve."""
    if board.is_checkmate():
        return -MATE
    if board.is_stalemate() or board.is_insufficient_material():
        return 0

    endgame = _is_endgame(board)
    score = 0
    for square, piece in board.piece_map().items():
        value = PIECE_VALUE[piece.piece_type]
        if piece.piece_type == chess.KING:
            table = KING_END_TABLE if endgame else KING_MIDDLE_TABLE
        else:
            table = TABLES[piece.piece_type]
        index = chess.square_mirror(square) if piece.color == chess.WHITE else square
        value += table[index]
        score += value if piece.color == chess.WHITE else -value

    return score if board.turn == chess.WHITE else -score


def _move_score(board: chess.Board, move: chess.Move) -> int:
    score = 0
    if move.promotion:
        score += 800 + PIECE_VALUE.get(move.promotion, 0)
    if board.is_capture(move):
        victim = board.piece_at(move.to_square)
        if victim is None:
            # Captura al paso: el peón vale lo mismo que en cualquier captura.
            victim_value = PIECE_VALUE[chess.PAWN]
        else:
            victim_value = PIECE_VALUE[victim.piece_type]
        attacker = board.piece_at(move.from_square)
        attacker_value = PIECE_VALUE[attacker.piece_type] if attacker else 0
        score += 1000 + victim_value * 10 - attacker_value
    elif board.gives_check(move):
        score += 60
    if move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
        score += 8
    return score


def _ordered_moves(board: chess.Board) -> List[chess.Move]:
    return sorted(board.legal_moves, key=lambda move: _move_score(board, move), reverse=True)


def _quiesce(board: chess.Board, alpha: int, beta: int, deadline: float, stats: Dict[str, int], depth: int) -> int:
    stats["nodes"] += 1
    if stats["nodes"] % 512 == 0 and time.monotonic() > deadline:
        raise _Abort

    stand_pat = evaluate(board)
    if stand_pat >= beta:
        return beta
    if stand_pat > alpha:
        alpha = stand_pat
    if depth >= 3:
        return alpha

    captures = [move for move in board.legal_moves if board.is_capture(move) or move.promotion]
    captures.sort(key=lambda move: _move_score(board, move), reverse=True)
    for move in captures:
        board.push(move)
        try:
            score = -_quiesce(board, -beta, -alpha, deadline, stats, depth + 1)
        finally:
            board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


def _negamax(
    board: chess.Board,
    depth: int,
    alpha: int,
    beta: int,
    ply: int,
    deadline: float,
    stats: Dict[str, int],
) -> int:
    stats["nodes"] += 1
    if stats["nodes"] % 512 == 0 and time.monotonic() > deadline:
        raise _Abort

    if board.is_checkmate():
        return -MATE + ply
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    if board.is_seventyfive_moves() or board.is_fivefold_repetition():
        return 0
    if depth <= 0:
        return _quiesce(board, alpha, beta, deadline, stats, 0)

    best = -INF
    for move in _ordered_moves(board):
        board.push(move)
        try:
            score = -_negamax(board, depth - 1, -beta, -alpha, ply + 1, deadline, stats)
        finally:
            board.pop()
        if score > best:
            best = score
        if score > alpha:
            alpha = score
        if alpha >= beta:
            break
    return best


def _root_search(
    board: chess.Board,
    depth: int,
    deadline: float,
) -> List[Tuple[int, chess.Move]]:
    """Puntúa las jugadas de la raíz que mejoran alfa (esas cotas son exactas)."""
    exact: List[Tuple[int, chess.Move]] = []
    alpha = -INF
    stats = {"nodes": 0}

    for move in _ordered_moves(board):
        previous = alpha
        board.push(move)
        try:
            score = -_negamax(board, depth - 1, -INF, -alpha, 1, deadline, stats)
        finally:
            board.pop()
        if score > previous:
            exact.append((score, move))
            alpha = score
    return exact


def choose_move(board: chess.Board, level: str = "normal", rng: Optional[random.Random] = None) -> Optional[chess.Move]:
    """Devuelve el movimiento elegido o None si no hay jugadas legales."""
    rng = rng or random.Random()
    config = LEVELS.get(level, LEVELS["normal"])
    legal = list(board.legal_moves)
    if not legal:
        return None

    # Los niveles fáciles cometen errores a propósito de vez en cuando.
    if rng.random() < config["blunder"]:
        return rng.choice(legal)

    work = board.copy(stack=False)
    deadline = time.monotonic() + config["budget"]
    margin = {"easy": 30, "normal": 8, "hard": 0}.get(level, 8)

    best: Optional[chess.Move] = legal[0]
    for depth in range(1, int(config["depth"]) + 1):
        try:
            results = _root_search(work, depth, deadline)
        except _Abort:
            break
        if not results:
            break
        top = max(score for score, _move in results)
        candidates = [move for score, move in results if score >= top - margin]
        best = rng.choice(candidates)
    return best
