"""UCI front end: `python -m engine`. Speaks enough UCI for lichess-bot and scripts/match.py."""
import sys

import chess

from .search import search

NAME = "StarterBot"
AUTHOR = "you and your agents"


def parse_position(tokens):
    """tokens: everything after the word 'position'."""
    board = chess.Board()
    moves = []
    if "moves" in tokens:
        i = tokens.index("moves")
        tokens, moves = tokens[:i], tokens[i + 1:]
    if tokens and tokens[0] == "fen":
        board = chess.Board(" ".join(tokens[1:]))
    for uci in moves:
        board.push_uci(uci)
    return board


def parse_go(tokens):
    """tokens: everything after the word 'go'. Returns {name: int} for the numeric parameters."""
    params = {}
    for name in ("depth", "movetime", "wtime", "btime", "winc", "binc"):
        if name in tokens:
            try:
                params[name] = int(tokens[tokens.index(name) + 1])
            except (IndexError, ValueError):
                pass
    if "depth" in params:
        params["depth"] = max(1, params["depth"])
    return params


def time_budget(params, turn):
    """Seconds to spend on this move, or None when `go` set no time control.

    A plain fraction of the remaining clock plus half the increment, capped at half the clock so
    a short clock is never bet on a single move.
    """
    if "movetime" in params:
        return max(params["movetime"], 1) / 1000
    remaining = params.get("wtime" if turn == chess.WHITE else "btime")
    if remaining is None:
        return None
    increment = params.get("winc" if turn == chess.WHITE else "binc", 0)
    budget = min(remaining / 30 + increment / 2, remaining / 2)
    return max(budget, 1) / 1000


def main():
    board = chess.Board()
    tt = {}  # transposition table, kept warm across moves and cleared on ucinewgame
    for line in sys.stdin:
        tokens = line.split()
        if not tokens:
            continue
        cmd = tokens[0]
        if cmd == "uci":
            print(f"id name {NAME}")
            print(f"id author {AUTHOR}")
            print("uciok")
        elif cmd == "isready":
            print("readyok")
        elif cmd == "ucinewgame":
            board = chess.Board()
            tt.clear()
        elif cmd == "position":
            board = parse_position(tokens[1:])
        elif cmd == "go":
            params = parse_go(tokens[1:])
            def report(depth, score, nodes, elapsed):
                print(f"info depth {depth} score cp {score} nodes {nodes} "
                      f"time {int(elapsed * 1000)}", flush=True)
            move, _, _, _ = search(board, max_depth=params.get("depth"),
                                   movetime=time_budget(params, board.turn), info=report, tt=tt)
            print(f"bestmove {move.uci() if move else '0000'}")
        elif cmd == "quit":
            break
        sys.stdout.flush()


if __name__ == "__main__":
    main()
