"""Correctness checks every PR must keep green: UCI handshake, legal moves, basic tactics."""
import subprocess
import sys
from pathlib import Path

import chess
import pytest

from engine.search import best_move, move_order_score, ordered_moves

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


# (name, FEN, expected best move in UCI, depth)
TACTICS = [
    ("mate in 1, back rank", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a8", 2),
    ("take the hanging queen", "4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1", "d2d5", 2),
    ("black to move takes the hanging rook", "4k3/8/8/8/3r4/8/8/3R2K1 b - - 0 1", "d4d1", 2),
]


@pytest.mark.parametrize("name,fen,expected,depth", TACTICS, ids=[t[0] for t in TACTICS])
def test_tactics(name, fen, expected, depth):
    move, _, _ = best_move(chess.Board(fen), depth)
    assert move.uci() == expected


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


def test_no_legal_moves_returns_none():
    stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stalemate.is_stalemate()
    move, _, _ = best_move(stalemate, 2)
    assert move is None
