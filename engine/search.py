"""Negamax with alpha-beta, move ordering (MVV-LVA captures, killer moves, history),
a transposition table, quiescence, repetition/fifty-move awareness, and iterative
deepening under time management. Evaluation is material plus piece-square tables.
"""
import time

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
# Reserved from the move budget for getting bestmove onto the wire.
TIME_MARGIN = 0.025
# The deadline is only checked every this many nodes; keep it cheap but responsive.
NODES_PER_TIME_CHECK = 256
# Delta pruning: skip a capture in quiescence when even winning the victim outright,
# plus this margin, cannot lift the score to alpha.
DELTA_MARGIN = 200
# Transposition table: entries are key -> (depth, score, bound, best_move). The key is
# python-chess's internal transposition key (the same one is_repetition uses): measured at
# 0.5us per call against 9.5us for chess.polyglot.zobrist_hash — the zobrist loop over
# pieces costs half a move generation per node, which defeats the point of the table.
TT_EXACT, TT_LOWER, TT_UPPER = 0, 1, 2
TT_MAX_ENTRIES = 500_000  # bounded memory: stale generations are evicted when full
# The table maps key -> (depth, score, bound, best_move, generation). The generation
# lives in the table itself under the string key "gen" (position keys are tuples, so
# they cannot collide) and is bumped once per search() call, i.e. per move decision.
# Scores at least this close to MATE are mate scores and are stored relative to the node
# (not the root) so a hit at a different ply still announces the right distance to mate.
MATE_THRESHOLD = MATE - 1000


class SearchTimeout(Exception):
    """Raised inside negamax when the deadline passes; the current depth is discarded."""


# Piece-square tables from the Simplified Evaluation Function (Chess Programming Wiki,
# Tomasz Michniewski). Written visually: first row is rank 8, last row is rank 1, files a-h.
# For a white piece on square sq the bonus is TABLE[sq ^ 56] (that XOR turns a1 into the
# bottom-left visual entry); for a black piece it is TABLE[sq], which mirrors the board.
PST = {
    chess.PAWN: (
          0,   0,   0,   0,   0,   0,   0,   0,
         50,  50,  50,  50,  50,  50,  50,  50,
         10,  10,  20,  30,  30,  20,  10,  10,
          5,   5,  10,  25,  25,  10,   5,   5,
          0,   0,   0,  20,  20,   0,   0,   0,
          5,  -5, -10,   0,   0, -10,  -5,   5,
          5,  10,  10, -20, -20,  10,  10,   5,
          0,   0,   0,   0,   0,   0,   0,   0),
    chess.KNIGHT: (
        -50, -40, -30, -30, -30, -30, -40, -50,
        -40, -20,   0,   0,   0,   0, -20, -40,
        -30,   0,  10,  15,  15,  10,   0, -30,
        -30,   5,  15,  20,  20,  15,   5, -30,
        -30,   0,  15,  20,  20,  15,   0, -30,
        -30,   5,  10,  15,  15,  10,   5, -30,
        -40, -20,   0,   5,   5,   0, -20, -40,
        -50, -40, -30, -30, -30, -30, -40, -50),
    chess.BISHOP: (
        -20, -10, -10, -10, -10, -10, -10, -20,
        -10,   0,   0,   0,   0,   0,   0, -10,
        -10,   0,   5,  10,  10,   5,   0, -10,
        -10,   5,   5,  10,  10,   5,   5, -10,
        -10,   0,  10,  10,  10,  10,   0, -10,
        -10,  10,  10,  10,  10,  10,  10, -10,
        -10,   5,   0,   0,   0,   0,   5, -10,
        -20, -10, -10, -10, -10, -10, -10, -20),
    chess.ROOK: (
          0,   0,   0,   0,   0,   0,   0,   0,
          5,  10,  10,  10,  10,  10,  10,   5,
         -5,   0,   0,   0,   0,   0,   0,  -5,
         -5,   0,   0,   0,   0,   0,   0,  -5,
         -5,   0,   0,   0,   0,   0,   0,  -5,
         -5,   0,   0,   0,   0,   0,   0,  -5,
         -5,   0,   0,   0,   0,   0,   0,  -5,
          0,   0,   0,   5,   5,   0,   0,   0),
    chess.QUEEN: (
        -20, -10, -10,  -5,  -5, -10, -10, -20,
        -10,   0,   0,   0,   0,   0,   0, -10,
        -10,   0,   5,   5,   5,   5,   0, -10,
         -5,   0,   5,   5,   5,   5,   0,  -5,
          0,   0,   5,   5,   5,   5,   0,  -5,
        -10,   5,   5,   5,   5,   5,   0, -10,
        -10,   0,   5,   0,   0,   0,   0, -10,
        -20, -10, -10,  -5,  -5, -10, -10, -20),
    chess.KING: (
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -20, -30, -30, -40, -40, -30, -30, -20,
        -10, -20, -20, -20, -20, -20, -20, -10,
         20,  20,   0,   0,   0,   0,  20,  20,
         20,  30,  10,   0,   0,  10,  30,  20),
}
# Once the queens are off, the king should centralise and march, not hide.
KING_ENDGAME = (
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10,   0,   0, -10, -20, -30,
    -30, -10,  20,  30,  30,  20, -10, -30,
    -30, -10,  30,  40,  40,  30, -10, -30,
    -30, -10,  30,  40,  40,  30, -10, -30,
    -30, -10,  20,  30,  30,  20, -10, -30,
    -30, -30,   0,   0,   0,   0, -30, -30,
    -50, -30, -30, -30, -30, -30, -50, -50)


# Manhattan distance to the nearest of the four centre squares: 0 (centre) .. 6 (corner).
_CENTER_DISTANCE = tuple(
    min(chess.square_manhattan_distance(sq, centre)
        for centre in (chess.D4, chess.E4, chess.D5, chess.E5))
    for sq in chess.SQUARES)
# Mop-up weights, per manhattan step. They must beat the KING_ENDGAME table's per-square
# steps (up to ~20), which otherwise pull both kings to the centre and flatten the
# gradient the winning side needs to make progress.
_MOP_UP_EDGE = 25
_MOP_UP_NEAR = 15


def _mop_up(board: chess.Board, winner: chess.Color) -> int:
    """Bonus for cornering a bare king: drive it to the edge, bring the kings together."""
    loser_king = board.king(not winner)
    winner_king = board.king(winner)
    return (_MOP_UP_EDGE * _CENTER_DISTANCE[loser_king]
            + _MOP_UP_NEAR * (14 - chess.square_manhattan_distance(winner_king, loser_king)))


def evaluate(board: chess.Board) -> int:
    """Material plus piece-square bonuses in centipawns, from the side to move's view.

    Against a bare king, with at least a rook's material edge, a mop-up term is added:
    material + PST alone score every shuffle of a won KRvK the same, so the search
    drifts into the fifty-move rule instead of mating (issue #25).
    """
    score = 0
    white_material = black_material = 0
    no_queens = not board.pieces(chess.QUEEN, chess.WHITE) \
        and not board.pieces(chess.QUEEN, chess.BLACK)
    for piece_type, value in PIECE_VALUES.items():
        table = KING_ENDGAME if piece_type == chess.KING and no_queens else PST[piece_type]
        for sq in board.pieces(piece_type, chess.WHITE):
            white_material += value
            score += value + table[sq ^ 56]
        for sq in board.pieces(piece_type, chess.BLACK):
            black_material += value
            score -= value + table[sq]
    if black_material == 0 and white_material >= PIECE_VALUES[chess.ROOK]:
        score += _mop_up(board, chess.WHITE)
    elif white_material == 0 and black_material >= PIECE_VALUES[chess.ROOK]:
        score -= _mop_up(board, chess.BLACK)
    return score if board.turn == chess.WHITE else -score


# Captures are tried first, ordered by most valuable victim then least valuable attacker
# (MVV-LVA), then promotions, then killer moves, then the remaining quiet moves by
# history score (quiet moves that caused beta cutoffs elsewhere in the tree).
_CAPTURE_BONUS = 1_000_000
_PROMOTION_BONUS = 100_000
_KILLER_BONUS = 90_000
# History scores are clamped below the killer bonus so a long game's accumulated
# counters can never outrank this ply's killers.
_HISTORY_CAP = _KILLER_BONUS - 100
# For ordering only: capturing with the king is legal but should be tried after other
# recaptures, so it ranks as the most valuable attacker instead of PIECE_VALUES' 0.
_KING_ATTACKER_VALUE = 10_000


def move_order_score(board: chess.Board, move: chess.Move, killers=(),
                     history: dict | None = None) -> int:
    """Ordering score for `move`; higher means search it earlier.

    `killers` is this ply's killer list (quiet moves that caused a beta cutoff here;
    first slot is the most recent). `history` maps (turn, from_square, to_square) to a
    counter raised on every quiet beta cutoff anywhere in the tree.
    """
    score = 0
    if board.is_capture(move):
        victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        attacker = board.piece_type_at(move.from_square)
        attacker_value = _KING_ATTACKER_VALUE if attacker == chess.KING else PIECE_VALUES[attacker]
        score += _CAPTURE_BONUS + 10 * PIECE_VALUES[victim] - attacker_value
    elif move in killers:
        score += _KILLER_BONUS - list(killers).index(move)
    elif history is not None:
        score += min(history.get((board.turn, move.from_square, move.to_square), 0),
                     _HISTORY_CAP)
    if move.promotion:
        score += _PROMOTION_BONUS + PIECE_VALUES[move.promotion]
    return score


def ordered_moves(board: chess.Board) -> list:
    """Legal moves sorted for the search: captures (MVV-LVA), promotions, quiet moves."""
    return sorted(board.legal_moves, key=lambda move: move_order_score(board, move), reverse=True)


def quiescence(board: chess.Board, alpha: int, beta: int, ply: int, stats: dict,
               deadline: float | None = None) -> int:
    """Search only captures until the position is quiet, so the horizon falls on a
    position whose static evaluation can be trusted.

    Stand-pat: the side to move may decline all captures and take the static score, so a
    position is never forced below what doing "nothing tactical" is worth.

    In check there is no stand-pat (doing nothing is not an option) and every legal evasion
    is searched, not just captures: a horizon check is exactly where the static evaluation
    cannot be trusted, and standing pat there hid forks and mates (#22). No legal evasion
    in check is checkmate.
    """
    stats["nodes"] += 1
    if deadline is not None and stats["nodes"] % NODES_PER_TIME_CHECK == 0 \
            and time.perf_counter() >= deadline:
        raise SearchTimeout
    if board.is_check():
        evasions = sorted(board.legal_moves,
                          key=lambda move: move_order_score(board, move), reverse=True)
        if not evasions:
            return -MATE + ply
        best = -MATE
        for move in evasions:
            board.push(move)
            score = -quiescence(board, -beta, -alpha, ply + 1, stats, deadline)
            board.pop()
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break
        return best
    stand_pat = evaluate(board)
    best = stand_pat
    if best >= beta:
        return best
    if best > alpha:
        alpha = best
    captures = sorted(board.generate_legal_captures(),
                      key=lambda move: move_order_score(board, move), reverse=True)
    for move in captures:
        victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        gain = PIECE_VALUES[victim]
        if move.promotion:
            gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
        if stand_pat + gain + DELTA_MARGIN <= alpha:
            continue
        board.push(move)
        score = -quiescence(board, -beta, -alpha, ply + 1, stats, deadline)
        board.pop()
        if score > best:
            best = score
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best


def _to_tt_score(score: int, ply: int) -> int:
    """Root-relative mate score -> node-relative, for storing."""
    if score >= MATE_THRESHOLD:
        return score + ply
    if score <= -MATE_THRESHOLD:
        return score - ply
    return score


def _from_tt_score(score: int, ply: int) -> int:
    """Node-relative mate score -> root-relative, for probing."""
    if score >= MATE_THRESHOLD:
        return score - ply
    if score <= -MATE_THRESHOLD:
        return score + ply
    return score


def _tt_store(tt: dict, gen: int, key, depth: int, score: int, bound: int, move) -> None:
    """Store an entry, depth-preferred: within one generation a deeper entry for the
    same position is kept over a shallower one; an entry from an older generation is
    always replaced. A full table first evicts stale generations, and clears wholesale
    only if everything is current (bounded memory either way). `gen` is the caller's
    copy of tt["gen"], passed in so the hot path does not re-read it per store."""
    old = tt.get(key)
    if old is not None and old[0] > depth and old[4] == gen:
        return
    if old is None and len(tt) >= TT_MAX_ENTRIES:
        stale = [k for k, v in tt.items() if k != "gen" and v[4] != gen]
        if stale:
            for k in stale:
                del tt[k]
        else:
            tt.clear()
            tt["gen"] = gen
    tt[key] = (depth, score, bound, move, gen)


# Null-move pruning: depth reduction for the "pass and see" search.
NULL_MOVE_REDUCTION = 2


def _has_pieces(board: chess.Board, color: chess.Color) -> bool:
    """True when `color` has at least one piece that is not a pawn or the king, so
    passing cannot be the best option only because of zugzwang."""
    return any(board.pieces(pt, color)
               for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN))


def negamax(board: chess.Board, depth: int, alpha: int, beta: int, ply: int, stats: dict,
            deadline: float | None = None, tt: dict | None = None,
            killers: dict | None = None, history: dict | None = None,
            gen: int = 0, null_ok: bool = True) -> int:
    stats["nodes"] += 1
    if deadline is not None and stats["nodes"] % NODES_PER_TIME_CHECK == 0 \
            and time.perf_counter() >= deadline:
        raise SearchTimeout
    # Path-dependent draw rules come before the transposition table: a repeated position is
    # a draw on this path no matter what the table remembers about it. Gated on the half-move
    # clock because a repetition needs at least four reversible half-moves and is_repetition
    # walks the move stack. (is_repetition(2): any second occurrence counts, so the engine
    # avoids repeating when ahead and heads for repetition when behind.)
    if board.halfmove_clock >= 4 and (board.is_fifty_moves() or board.is_repetition(2)):
        if not any(board.legal_moves):
            return -MATE + ply if board.is_check() else 0  # mate on the hundredth half-move
        return 0

    alpha_original = alpha
    tt_move = None
    key = None
    if tt is not None:
        key = board._transposition_key()
        entry = tt.get(key)
        if entry is not None:
            tt_depth, tt_score, tt_bound, tt_move, _ = entry
            if tt_depth >= depth:
                score = _from_tt_score(tt_score, ply)
                if tt_bound == TT_EXACT:
                    return score
                if tt_bound == TT_LOWER and score > alpha:
                    alpha = score
                elif tt_bound == TT_UPPER and score < beta:
                    beta = score
                if alpha >= beta:
                    return score

    moves = list(board.legal_moves)
    if not moves:
        # Checkmate (prefer the fastest one) or stalemate.
        return -MATE + ply if board.is_check() else 0
    if board.is_insufficient_material():
        return 0
    if depth == 0:
        return quiescence(board, alpha, beta, ply, stats, deadline)

    # Null-move pruning: if passing (an illegal luxury) still beats beta after a reduced
    # search, a real move will too, so the node is pruned. Guards: never in check (the
    # pass would be illegal in spirit as well), never twice in a row, not in mate-score
    # windows, and only with non-pawn material so zugzwang cannot be the refutation.
    if (null_ok and depth >= 3 and beta < MATE_THRESHOLD and not board.is_check()
            and _has_pieces(board, board.turn) and evaluate(board) >= beta):
        # The static-eval gate keeps the attempt rate down: a null search only stands a
        # chance of failing high when standing pat already does.
        board.push(chess.Move.null())
        score = -negamax(board, depth - 1 - NULL_MOVE_REDUCTION, -beta, -beta + 1, ply + 1,
                         stats, deadline, tt, killers, history, gen, False)
        board.pop()
        if score >= beta:
            return score

    ply_killers = killers.get(ply, ()) if killers is not None else ()
    moves.sort(key=lambda move: move_order_score(board, move, ply_killers, history),
               reverse=True)
    if tt_move is not None and tt_move in moves:
        # The table's best move (usually from the previous iterative-deepening pass) first.
        moves.remove(tt_move)
        moves.insert(0, tt_move)
    best = -MATE
    best_move_here = None
    for move in moves:
        board.push(move)
        score = -negamax(board, depth - 1, -beta, -alpha, ply + 1, stats, deadline, tt,
                         killers, history, gen)
        board.pop()
        if score > best:
            best = score
            best_move_here = move
        if best > alpha:
            alpha = best
        if alpha >= beta:
            # A quiet move that refuted this position is likely to refute siblings too:
            # remember it as a killer for this ply and raise its history counter.
            if killers is not None and not board.is_capture(move) and not move.promotion:
                slot = killers.setdefault(ply, [None, None])
                if slot[0] != move:
                    slot[1], slot[0] = slot[0], move
                if history is not None:
                    hkey = (board.turn, move.from_square, move.to_square)
                    history[hkey] = history.get(hkey, 0) + depth * depth
            break

    if tt is not None:
        if best <= alpha_original:
            bound = TT_UPPER
        elif best >= beta:
            bound = TT_LOWER
        else:
            bound = TT_EXACT
        _tt_store(tt, gen, key, depth, _to_tt_score(best, ply), bound, best_move_here)
    return best


def _root_search(board: chess.Board, depth: int, stats: dict, deadline: float | None,
                 tt: dict | None = None, killers: dict | None = None,
                 history: dict | None = None, gen: int = 0):
    best, best_score = None, -MATE
    alpha, beta = -MATE, MATE
    moves = ordered_moves(board)
    if tt is not None:
        entry = tt.get(board._transposition_key())
        if entry is not None and entry[3] in moves:
            # Previous iteration's best move first: with a good first move alpha rises
            # immediately and the rest of the root moves are refuted cheaply.
            moves.remove(entry[3])
            moves.insert(0, entry[3])
    for move in moves:
        board.push(move)
        score = -negamax(board, depth - 1, -beta, -alpha, 1, stats, deadline, tt,
                         killers, history, gen)
        board.pop()
        if best is None or score > best_score:
            best, best_score = move, score
        if best_score > alpha:
            alpha = best_score
    return best, best_score


def search(board: chess.Board, max_depth: int | None = None, movetime: float | None = None,
           info=None, tt: dict | None = None):
    """Iterative deepening. Returns (move, score_cp, nodes, completed_depth).

    `movetime` is the whole budget for this move in seconds; the search keeps the best move of
    the last completed depth and returns before the budget runs out (TIME_MARGIN is reserved for
    I/O). Depth 1 always completes so there is always a move to play. `info(depth, score, nodes,
    elapsed)` is called after each completed depth. With neither limit, DEFAULT_DEPTH is used.
    `tt` is the transposition table; pass the same dict across calls to keep it warm between
    moves of a game (the UCI loop does), or leave it None for a fresh table per search.
    """
    if max_depth is None and movetime is None:
        max_depth = DEFAULT_DEPTH
    if tt is None:
        tt = {}
    # One generation per move decision: replacement prefers entries of the current
    # search, so a warm table ages out rather than filling up with stale positions.
    gen = tt.get("gen", 0) + 1
    tt["gen"] = gen
    # Killers and history are per-move-decision state: fresh here, shared across the
    # iterative-deepening passes below (a depth-N cutoff move seeds depth N+1's ordering).
    killers: dict = {}
    history: dict = {}
    start = time.perf_counter()
    deadline = start + movetime - TIME_MARGIN if movetime is not None else None
    board = board.copy()  # a timeout can leave moves pushed; never mutate the caller's board
    stats = {"nodes": 0}
    best, best_score, completed = None, -MATE, 0
    depth = 0
    while max_depth is None or depth < max_depth:
        depth += 1
        try:
            # Depth 1 ignores the deadline: it is near-instant and guarantees a legal move.
            result = _root_search(board, depth, stats, deadline if depth > 1 else None, tt,
                                  killers, history, gen)
        except SearchTimeout:
            break
        best, best_score = result
        completed = depth
        elapsed = time.perf_counter() - start
        if info is not None:
            info(completed, best_score, stats["nodes"], elapsed)
        if best is None:
            break  # no legal moves; deeper search will not invent one
        if deadline is not None and time.perf_counter() >= deadline:
            break
        # The next depth costs several times the last one; starting it with less than half
        # the budget left mostly burns time on a depth that will be discarded.
        if movetime is not None and elapsed >= movetime / 2:
            break
    return best, best_score, stats["nodes"], completed


def best_move(board: chess.Board, depth: int = DEFAULT_DEPTH):
    """Return (move, score_cp, nodes). `move` is None when the side to move has no legal move."""
    move, score, nodes, _ = search(board, max_depth=depth)
    return move, score, nodes
