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


# Captures are tried first, ordered by most valuable victim then least valuable attacker
# (MVV-LVA), then promotions, then the remaining quiet moves in generation order.
_CAPTURE_BONUS = 1_000_000
_PROMOTION_BONUS = 100_000
# For ordering only: capturing with the king is legal but should be tried after other
# recaptures, so it ranks as the most valuable attacker instead of PIECE_VALUES' 0.
_KING_ATTACKER_VALUE = 10_000


def move_order_score(board: chess.Board, move: chess.Move) -> int:
    """Ordering score for `move`; higher means search it earlier."""
    score = 0
    if board.is_capture(move):
        victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        attacker = board.piece_type_at(move.from_square)
        attacker_value = _KING_ATTACKER_VALUE if attacker == chess.KING else PIECE_VALUES[attacker]
        score += _CAPTURE_BONUS + 10 * PIECE_VALUES[victim] - attacker_value
    if move.promotion:
        score += _PROMOTION_BONUS + PIECE_VALUES[move.promotion]
    return score


def ordered_moves(board: chess.Board) -> list:
    """Legal moves sorted for the search: captures (MVV-LVA), promotions, quiet moves."""
    return sorted(board.legal_moves, key=lambda move: move_order_score(board, move), reverse=True)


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

    moves.sort(key=lambda move: move_order_score(board, move), reverse=True)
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
    for move in ordered_moves(board):
        board.push(move)
        score = -negamax(board, depth - 1, -beta, -alpha, 1, stats)
        board.pop()
        if best is None or score > best_score:
            best, best_score = move, score
        if best_score > alpha:
            alpha = best_score
    return best, best_score, stats["nodes"]
