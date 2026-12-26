"""Seed search: fixed-depth negamax with alpha-beta and a material-only evaluation.

This is deliberately basic. Improvements (move ordering, quiescence, piece-square tables,
iterative deepening, time management, repetition handling) are tracked as GitHub issues.
"""
import chess

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}
MATE = 100_000
DEFAULT_DEPTH = 3


def evaluate(board: chess.Board) -> int:
    """Material balance in centipawns, from the side to move's point of view."""
    score = 0
    for piece_type, value in PIECE_VALUES.items():
        score += value * len(board.pieces(piece_type, chess.WHITE))
        score -= value * len(board.pieces(piece_type, chess.BLACK))
    return score if board.turn == chess.WHITE else -score


def negamax(board: chess.Board, depth: int, alpha: int, beta: int, ply: int, stats: dict) -> int:
    stats["nodes"] += 1
    moves = list(board.legal_moves)
    if not moves:
        # Checkmate (prefer the fastest one) or stalemate.
        return -MATE + ply if board.is_check() else 0
    if board.is_insufficient_material():
        return 0
    if depth == 0:
        return evaluate(board)

    best = -MATE
    for move in moves:
        board.push(move)
        score = -negamax(board, depth - 1, -beta, -alpha, ply + 1, stats)
        board.pop()
        if score > best:
            best = score
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best


def best_move(board: chess.Board, depth: int = DEFAULT_DEPTH):
    """Return (move, score_cp, nodes). `move` is None when the side to move has no legal move."""
    stats = {"nodes": 0}
    best, best_score = None, -MATE
    alpha, beta = -MATE, MATE
    for move in board.legal_moves:
        board.push(move)
        score = -negamax(board, depth - 1, -beta, -alpha, 1, stats)
        board.pop()
        if best is None or score > best_score:
            best, best_score = move, score
        if best_score > alpha:
            alpha = best_score
    return best, best_score, stats["nodes"]
