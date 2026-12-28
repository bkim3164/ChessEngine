"""Correctness checks every PR must keep green: UCI handshake, legal moves, basic tactics."""
import csv
import subprocess
import sys
import time
from pathlib import Path

import chess
import pytest

from engine.__main__ import time_budget
from engine.search import (MATE, PIECE_VALUES, best_move, evaluate, move_order_score,
                           negamax, ordered_moves, quiescence, search)

ROOT = Path(__file__).resolve().parent.parent


def uci_session(commands):
    out = subprocess.run(
        [sys.executable, "-m", "engine"],
        input="\n".join(commands) + "\nquit\n",
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    return out.stdout.splitlines()


def test_uci_handshake():
    lines = uci_session(["uci", "isready"])
    assert "uciok" in lines
    assert "readyok" in lines
    assert any(line.startswith("id name ") for line in lines)


def test_bestmove_is_legal_from_startpos_with_moves():
    lines = uci_session(["position startpos moves e2e4 e7e5 g1f3", "go depth 2"])
    best = [line for line in lines if line.startswith("bestmove ")]
    assert len(best) == 1
    board = chess.Board()
    for uci in ["e2e4", "e7e5", "g1f3"]:
        board.push_uci(uci)
    assert chess.Move.from_uci(best[0].split()[1]) in board.legal_moves


def test_bestmove_from_fen():
    fen = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"
    lines = uci_session([f"position fen {fen}", "go depth 2"])
    best = [line for line in lines if line.startswith("bestmove ")][0].split()[1]
    assert chess.Move.from_uci(best) in chess.Board(fen).legal_moves


# The tactics regression suite lives in tests/data/tactics.csv: FEN, accepted move(s) in UCI
# (several when more than one move wins), search depth, and a comment. Every position was
# machine-verified when added: mates by exhaustive enumeration with python-chess, material
# tactics by checking the engine's solution; see issue #9.
def load_tactics():
    with open(ROOT / "tests" / "data" / "tactics.csv", newline="", encoding="utf-8") as f:
        return [(row["fen"], row["accepted_moves"].split(), int(row["depth"]), row["comment"])
                for row in csv.DictReader(f)]


TACTICS = load_tactics()


@pytest.mark.parametrize("fen,accepted,depth,comment", TACTICS, ids=[t[3] for t in TACTICS])
def test_tactics(fen, accepted, depth, comment):
    board = chess.Board(fen)
    assert board.is_valid(), f"bad FEN in tactics.csv: {fen}"
    move, _, _ = best_move(board, depth)
    assert move.uci() in accepted


def test_mate_in_one_is_played():
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")  # several mates exist; any is fine
    move, _, _ = best_move(board, 2)
    board.push(move)
    assert board.is_checkmate()


def test_mate_in_two_is_found_at_depth_3():
    # Two rooks ladder mate: 1.Rb7+ is not needed; any move leading to forced mate in 2 scores as mate.
    board = chess.Board("7k/8/8/8/8/8/R7/1R4K1 w - - 0 1")
    _, score, _ = best_move(board, 3)
    assert score > 90_000


# A busy middlegame (kiwipete): plenty of legal moves, so depth 4+ takes far longer than the
# budgets below and the deadline, not the natural end of the search, is what stops it.
KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"


@pytest.mark.parametrize("movetime", [0.05, 0.15])
def test_movetime_is_respected(movetime):
    board = chess.Board(KIWIPETE)
    start = time.perf_counter()
    move, _, _, depth = search(board, movetime=movetime)
    elapsed = time.perf_counter() - start
    assert move in board.legal_moves
    assert depth >= 1
    assert elapsed < movetime + 0.05  # small margin for the time-check granularity


def test_movetime_does_not_mutate_the_board():
    board = chess.Board(KIWIPETE)
    search(board, movetime=0.05)
    assert board.fen() == KIWIPETE


def test_iterative_deepening_reaches_deeper_with_more_time():
    board = chess.Board(KIWIPETE)
    _, _, _, shallow = search(board, movetime=0.05)
    _, _, _, deep = search(board, movetime=2.0)
    assert deep >= shallow
    assert deep >= 2


def test_depth_limit_still_works_without_a_clock():
    move, score, _, depth = search(chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"), max_depth=2)
    assert depth == 2
    assert move.uci() == "a1a8"
    assert score > 90_000


def test_time_budget_spends_a_sensible_fraction_of_the_clock():
    # 60s left, no increment: 1/30 of the clock.
    assert time_budget({"wtime": 60_000}, chess.WHITE) == pytest.approx(2.0)
    # Increment is worth half its value per move.
    assert time_budget({"wtime": 60_000, "winc": 2_000}, chess.WHITE) == pytest.approx(3.0)
    # Black reads btime/binc, not wtime/winc.
    assert time_budget({"wtime": 60_000, "btime": 3_000, "binc": 0}, chess.BLACK) == pytest.approx(0.1)
    # Never bet more than half a short clock on one move, and never return a zero budget.
    assert time_budget({"wtime": 100, "winc": 10_000}, chess.WHITE) == pytest.approx(0.05)
    assert time_budget({"wtime": 0}, chess.WHITE) == pytest.approx(0.001)
    # movetime is the budget itself; no time control at all means no budget.
    assert time_budget({"movetime": 250}, chess.WHITE) == pytest.approx(0.25)
    assert time_budget({}, chess.WHITE) is None


def test_uci_go_movetime_reports_depths_and_answers():
    lines = uci_session(["position startpos", "go movetime 200"])
    best = [line for line in lines if line.startswith("bestmove ")]
    assert len(best) == 1
    assert chess.Move.from_uci(best[0].split()[1]) in chess.Board().legal_moves
    depths = [int(line.split()[2]) for line in lines if line.startswith("info depth ")]
    assert depths == sorted(set(depths))  # one info line per completed depth, increasing
    assert depths and depths[0] == 1


def test_uci_go_with_clocks_answers_quickly():
    lines = uci_session(["position startpos moves e2e4", "go wtime 1000 btime 1000 winc 100 binc 100"])
    best = [line for line in lines if line.startswith("bestmove ")]
    assert len(best) == 1
    board = chess.Board()
    board.push_uci("e2e4")
    assert chess.Move.from_uci(best[0].split()[1]) in board.legal_moves


def test_move_ordering_mvv_lva():
    # White pawn, knight and rook can all take the queen on e5; the queen is the most valuable
    # victim, and among its attackers the pawn is the least valuable, so pawn takes queen goes first.
    board = chess.Board("4k3/8/8/2p1q3/3P4/3N4/8/4R1K1 w - - 0 1")
    moves = ordered_moves(board)
    assert moves[0] == chess.Move.from_uci("d4e5")  # pawn x queen: best victim, cheapest attacker
    captures = [m for m in moves if board.is_capture(m)]
    assert moves[: len(captures)] == captures  # all captures before all quiet moves
    scores = [move_order_score(board, m) for m in moves]
    assert scores == sorted(scores, reverse=True)
    # Victims ordered queen before pawn: knight x queen outranks any capture of the c5 pawn.
    assert captures.index(chess.Move.from_uci("d3e5")) < captures.index(chess.Move.from_uci("d4c5"))


def test_move_ordering_promotions_before_quiet_moves():
    board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    moves = ordered_moves(board)
    assert moves[0] == chess.Move.from_uci("a7a8q")  # queen promotion first
    promotions = [m for m in moves if m.promotion]
    assert moves[: len(promotions)] == promotions


def test_move_ordering_en_passant_scored_as_pawn_capture():
    board = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    ep = chess.Move.from_uci("e5d6")
    assert board.is_en_passant(ep)
    assert move_order_score(board, ep) > 0


def test_killers_and_history_order_quiet_moves():
    board = chess.Board()  # startpos: every move is quiet
    killer1, killer2 = chess.Move.from_uci("g2g3"), chess.Move.from_uci("b1c3")
    killers = [killer1, killer2]
    plain = chess.Move.from_uci("a2a3")
    historic = chess.Move.from_uci("d2d4")
    history = {(chess.WHITE, chess.D2, chess.D4): 64}
    # Killers above history moves above untouched quiet moves; killer slot 1 before slot 2.
    assert move_order_score(board, killer1, killers, history) \
        > move_order_score(board, killer2, killers, history) \
        > move_order_score(board, historic, killers, history) \
        > move_order_score(board, plain, killers, history)


def test_killers_and_history_stay_below_captures_and_promotions():
    # White: Ke1, Rd2, Pa7. Black: Ke8, Qd4. Rxd4 (capture) and a8=Q (promotion) must both
    # outrank a killer quiet move, which outranks any history score (the cap).
    board = chess.Board("4k3/P7/8/8/3q4/8/3R4/4K3 w - - 0 1")
    killer = chess.Move.from_uci("e1f1")
    huge_history = {(chess.WHITE, chess.D2, chess.D3): 10**9}
    capture = chess.Move.from_uci("d2d4")
    promotion = chess.Move.from_uci("a7a8q")
    historic = chess.Move.from_uci("d2d3")
    assert move_order_score(board, capture, [killer], huge_history) \
        > move_order_score(board, promotion, [killer], huge_history) \
        > move_order_score(board, killer, [killer], huge_history) \
        > move_order_score(board, historic, [killer], huge_history)


# Black's e5 pawn is defended by the d6 pawn; grabbing it trades the queen for a pawn.
DEFENDED_PAWN = "6k1/8/3p4/4p3/8/8/4Q3/6K1 w - - 0 1"


def test_quiescence_declines_a_defended_pawn_at_the_horizon():
    # At depth 1 the old fixed-depth search evaluated right after Qxe5 and saw +1 pawn;
    # quiescence keeps searching captures and sees dxe5 winning the queen.
    board = chess.Board(DEFENDED_PAWN)
    move, score, _ = best_move(board, 1)
    assert move.uci() != "e2e5"
    # Keeping the queen keeps the material edge: Q vs two pawns = +700 before piece-square
    # bonuses. The old search scored Qxe5 at roughly +800 (evaluated before the recapture)
    # and played it.
    assert 600 <= score <= 760


def test_quiescence_value_includes_the_recapture():
    board = chess.Board(DEFENDED_PAWN)
    board.push_uci("e2e5")
    score = quiescence(board, -MATE, MATE, 1, {"nodes": 0})
    # From Black's point of view after Qxe5: stand-pat is roughly -800, but dxe5 removes the
    # queen and leaves Black a pawn (plus its square bonus) up.
    assert PIECE_VALUES[chess.PAWN] <= score < 200


def test_quiescence_stand_pat_keeps_a_quiet_position_quiet():
    board = chess.Board()  # startpos: no captures at all
    assert quiescence(board, -MATE, MATE, 1, {"nodes": 0}) == 0


def test_hanging_queen_still_taken_immediately():
    move, _, _ = best_move(chess.Board("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1"), 1)
    assert move.uci() == "d2d5"


@pytest.mark.parametrize("fen", [
    chess.STARTING_FEN,
    KIWIPETE,
    "r1bq1rk1/pppp1ppp/2n2n2/2b1p3/2B1P3/2PP1N2/PP3PPP/RNBQ1RK1 w - - 0 6",
    "8/5k2/8/8/3K4/8/4P3/8 w - - 0 1",   # pawn endgame (no queens: endgame king table)
    "6k1/5ppp/8/8/8/8/8/R5K1 b - - 0 1",
    "k7/8/2K5/8/8/8/8/7R w - - 0 1",     # bare king: the mop-up term must mirror too
], ids=["startpos", "kiwipete", "italian", "pawn endgame", "rook endgame", "mop-up"])
def test_evaluation_is_symmetric(fen):
    # A position and its colour-flipped mirror must score the same for the side to move.
    board = chess.Board(fen)
    assert evaluate(board) == evaluate(board.mirror())


def test_startpos_evaluates_to_zero():
    assert evaluate(chess.Board()) == 0


def test_pst_prefers_the_centre_and_development():
    # 1.e4 beats 1.a3 (centre pawn), and Nf3 beats Nh3 (knight on the rim).
    def white_score_after(uci):
        board = chess.Board()
        board.push_uci(uci)
        return -evaluate(board)  # evaluate() is from Black's view after White's move
    assert white_score_after("e2e4") > white_score_after("a2a3")
    assert white_score_after("g1f3") > white_score_after("g1h3")


def test_fifty_move_rule_is_a_draw_in_search():
    # White is up queen and pawn but the half-move clock is at 99: every quiet move hits the
    # fifty-move rule one ply later and scores 0, so the engine must reset the clock with the
    # pawn to keep its winning score. (No mate in one exists here.)
    board = chess.Board("7k/8/5K2/8/8/8/2Q3P1/8 w - - 99 80")
    move, score, _ = best_move(board, 2)
    board.push(move)
    assert board.halfmove_clock == 0
    assert score > 400


# White is up a whole rook; a king-and-rook shuffle brings the position back twice.
# (A rook, not a queen: a queen on a1 would check h8 along the long diagonal.)
REPEAT_FEN = "7k/8/8/8/8/8/8/R5K1 w - - 0 1"
SHUFFLE = ["a1a2", "h8g8", "a2a1", "g8h8"]


def test_search_scores_a_second_occurrence_as_a_draw():
    board = chess.Board(REPEAT_FEN)
    for uci in SHUFFLE:
        board.push_uci(uci)
    # The position has now occurred twice in the history; negamax must call it a draw
    # even though White is a rook up.
    assert negamax(board, 2, -MATE, MATE, 1, {"nodes": 0}) == 0


def test_winning_side_avoids_creating_a_repetition():
    board = chess.Board(REPEAT_FEN)
    for uci in SHUFFLE:
        board.push_uci(uci)
    move, score, _ = best_move(board, 2)
    board.push(move)
    assert not board.is_repetition(2)  # the winning side keeps the game going
    assert score > 400


def test_tt_same_results_fewer_nodes():
    # The table must change the cost of the search, never its answer.
    for fen, depth in [(KIWIPETE, 3), (chess.STARTING_FEN, 4)]:
        board = chess.Board(fen)
        move_tt, score_tt, nodes_tt, _ = search(board, max_depth=depth)
        bare = {"nodes": 0}
        score_bare = negamax(board.copy(), depth, -MATE, MATE, 0, bare, tt=None)
        assert score_tt == score_bare
        assert move_tt in board.legal_moves


def test_killers_history_same_score_fewer_nodes():
    # Like the TT, killer/history ordering must change the cost of the search, never its
    # result. A quiet-ish middlegame: most cutoffs there come from quiet moves, which is
    # what killers/history order (in kiwipete captures cause nearly every cutoff and the
    # node count barely moves).
    board = chess.Board("r1bq1rk1/pppp1ppp/2n2n2/2b1p3/2B1P3/2PP1N2/PP3PPP/RNBQ1RK1 w - - 0 6")
    plain, assisted = {"nodes": 0}, {"nodes": 0}
    score_plain = negamax(board.copy(), 4, -MATE, MATE, 0, plain, tt=None)
    score_assisted = negamax(board.copy(), 4, -MATE, MATE, 0, assisted, tt=None,
                             killers={}, history={})
    assert score_assisted == score_plain
    assert assisted["nodes"] < plain["nodes"]


def test_tt_cuts_nodes_at_depth_4():
    board = chess.Board(KIWIPETE)
    with_tt = {"nodes": 0}
    negamax(board.copy(), 4, -MATE, MATE, 0, with_tt, tt={})
    without = {"nodes": 0}
    negamax(board.copy(), 4, -MATE, MATE, 0, without, tt=None)
    assert with_tt["nodes"] < without["nodes"]


def test_tt_mate_scores_survive_a_warm_table():
    # Search a mate twice through the same table: the stored entry is ply-relative, so the
    # second (warm) search must announce the same distance to mate, not a shifted one.
    board = chess.Board("7k/8/8/8/8/8/R7/1R4K1 w - - 0 1")
    tt = {}
    _, first, _, _ = search(board, max_depth=3, tt=tt)
    _, second, _, _ = search(board, max_depth=3, tt=tt)
    assert first == second > 90_000


def test_tt_is_bounded(monkeypatch):
    import engine.search as es
    monkeypatch.setattr(es, "TT_MAX_ENTRIES", 50)
    tt = {}
    search(chess.Board(KIWIPETE), max_depth=3, tt=tt)
    assert len(tt) <= 50


def test_no_legal_moves_returns_none():
    stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stalemate.is_stalemate()
    move, _, _ = best_move(stalemate, 2)
    assert move is None


# Mop-up evaluation (#25): with a bare king against a decisive material edge, the
# search must see progress toward mate instead of shuffling into the fifty-move rule.

def self_play(fen, max_plies, depth=4):
    board = chess.Board(fen)
    tts = {chess.WHITE: {}, chess.BLACK: {}}  # own table per side, like a real game
    for _ in range(max_plies):
        if board.outcome(claim_draw=True):
            break
        move, _, _, _ = search(board, max_depth=depth, tt=tts[board.turn])
        board.push(move)
    return board.outcome(claim_draw=True)


def test_mop_up_converts_krk_within_the_fifty_move_rule():
    # The KRvK that was adjudicated a draw in the #23 match (both versions self-played
    # it into a fifty-move draw before the mop-up term existed).
    outcome = self_play("8/8/8/8/8/4K3/8/3k1R2 b - - 0 84", max_plies=80)
    assert outcome and outcome.termination == chess.Termination.CHECKMATE


def test_mop_up_converts_kqk():
    outcome = self_play("8/8/8/3Q4/8/2K5/8/6k1 w - - 0 1", max_plies=60)
    assert outcome and outcome.termination == chess.Termination.CHECKMATE


def test_mop_up_prefers_the_bare_king_cornered_and_the_kings_close():
    # Same material (R + K vs K), White to move in all three.
    cornered = evaluate(chess.Board("k7/8/2K5/8/8/8/8/7R w - - 0 1"))
    centred = evaluate(chess.Board("8/8/2K5/4k3/8/8/8/7R w - - 0 1"))
    assert cornered > centred
    kings_close = cornered
    kings_far = evaluate(chess.Board("k7/8/8/8/8/4K3/8/7R w - - 0 1"))
    assert kings_close > kings_far


def test_mop_up_inactive_when_the_defender_has_material():
    # With a black pawn on the board the mop-up gate must stay closed: the score is
    # plain material + PST, so adding the pawn changes the eval by roughly its value,
    # not by hundreds of mop-up centipawns.
    bare = evaluate(chess.Board("k7/8/2K5/8/8/8/8/7R w - - 0 1"))
    with_pawn = evaluate(chess.Board("k7/7p/2K5/8/8/8/8/7R w - - 0 1"))
    assert bare - with_pawn > 300  # mop-up (active only in `bare`) dwarfs the pawn swing


# Quiescence in check (#22): no stand-pat, every legal evasion searched, mates detected.

CHECK_FORK = "6k1/8/8/8/3Q4/3p4/4n3/6K1 w - - 0 1"  # Ne2+ forks Kg1 and Qd4, guarded by the d3 pawn


def test_quiescence_in_check_sees_the_fork():
    board = chess.Board(CHECK_FORK)
    assert board.is_check()
    # Statically White is a queen for knight-and-pawn up; the old quiescence stood pat on
    # that score even though every legal evasion runs into Nxd4 losing the queen.
    assert evaluate(board) > 300
    assert quiescence(board, -MATE, MATE, 1, {"nodes": 0}) < -200


def test_quiescence_detects_checkmate():
    board = chess.Board("R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1")  # back-rank mate
    assert board.is_checkmate()
    assert quiescence(board, -MATE, MATE, 3, {"nodes": 0}) == -MATE + 3


# TT replacement policy (#24): depth-preferred within a generation, age wins across
# generations, and a full table evicts stale generations before clearing wholesale.

def test_tt_store_keeps_the_deeper_entry_within_a_generation():
    from engine.search import TT_EXACT, _tt_store
    tt = {"gen": 1}
    _tt_store(tt, 1, "k", 5, 100, TT_EXACT, "m5")
    _tt_store(tt, 1, "k", 3, 200, TT_EXACT, "m3")   # shallower: ignored
    assert tt["k"] == (5, 100, TT_EXACT, "m5", 1)
    _tt_store(tt, 1, "k", 5, 300, TT_EXACT, "m5b")  # same depth: fresher result wins
    assert tt["k"] == (5, 300, TT_EXACT, "m5b", 1)


def test_tt_store_lets_a_new_generation_replace_a_deeper_old_entry():
    from engine.search import TT_EXACT, _tt_store
    tt = {"gen": 1}
    _tt_store(tt, 1, "k", 9, 100, TT_EXACT, "deep")
    tt["gen"] = 2
    _tt_store(tt, 2, "k", 2, 50, TT_EXACT, "shallow")
    assert tt["k"] == (2, 50, TT_EXACT, "shallow", 2)


def test_tt_store_evicts_stale_generations_when_full(monkeypatch):
    import engine.search as es
    monkeypatch.setattr(es, "TT_MAX_ENTRIES", 4)
    tt = {"gen": 1}
    es._tt_store(tt, 1, "a", 3, 0, es.TT_EXACT, None)
    es._tt_store(tt, 1, "b", 3, 0, es.TT_EXACT, None)
    es._tt_store(tt, 1, "c", 3, 0, es.TT_EXACT, None)  # len(tt) == 4, at the cap
    tt["gen"] = 2
    es._tt_store(tt, 2, "d", 3, 0, es.TT_EXACT, None)  # evicts a, b, c (stale), keeps d
    assert "d" in tt and "a" not in tt and "b" not in tt and "c" not in tt
    # All current-generation and full again: wholesale clear is the last resort.
    es._tt_store(tt, 2, "e", 3, 0, es.TT_EXACT, None)
    es._tt_store(tt, 2, "f", 3, 0, es.TT_EXACT, None)
    es._tt_store(tt, 2, "g", 3, 0, es.TT_EXACT, None)
    assert "g" in tt and tt["gen"] == 2 and len(tt) <= 4


# Null-move pruning (#30): cheaper trees, guarded against zugzwang and mate windows.

def test_null_move_cuts_nodes_at_fixed_depth(monkeypatch):
    # null_ok=False only pauses the right for one node (no two nulls in a row), so the
    # clean global off-switch for comparison is the material guard.
    import engine.search as es
    board = chess.Board(KIWIPETE)
    with_null, without = {"nodes": 0}, {"nodes": 0}
    es.negamax(board.copy(), 5, -MATE, MATE, 0, with_null, killers={}, history={})
    monkeypatch.setattr(es, "_has_pieces", lambda board, color: False)
    es.negamax(board.copy(), 5, -MATE, MATE, 0, without, killers={}, history={})
    assert with_null["nodes"] < without["nodes"]


def test_null_move_zugzwang_guard_needs_a_piece():
    from engine.search import _has_pieces
    assert not _has_pieces(chess.Board("8/5k2/8/8/3K4/8/4P3/8 w - - 0 1"), chess.WHITE)
    assert _has_pieces(chess.Board(KIWIPETE), chess.WHITE)


def test_null_move_does_not_spoil_a_pawn_endgame_win():
    # King in front of its pawn with the opposition: a pure-pawn zugzwang win. The
    # material guard disables null move here; the search must still find the breakthrough.
    board = chess.Board("4k3/8/4K3/4P3/8/8/8/8 w - - 0 1")
    move, score, _, _ = search(board, max_depth=9)  # the pawn queens at ply 9
    assert move.uci() in ("e6d6", "e6f6")
    assert score > 500
