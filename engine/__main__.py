"""UCI front end: `python -m engine`. Speaks enough UCI for lichess-bot and scripts/match.py."""
import sys

import chess

from .search import DEFAULT_DEPTH, best_move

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


def parse_depth(tokens):
    """The seed engine only honours `go depth N`; clocks and movetime are ignored (see issues)."""
    if "depth" in tokens:
        try:
            return max(1, int(tokens[tokens.index("depth") + 1]))
        except (IndexError, ValueError):
            pass
    return DEFAULT_DEPTH


def main():
    board = chess.Board()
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
        elif cmd == "position":
            board = parse_position(tokens[1:])
        elif cmd == "go":
            depth = parse_depth(tokens[1:])
            move, score, nodes = best_move(board, depth)
            print(f"info depth {depth} score cp {score} nodes {nodes}")
            print(f"bestmove {move.uci() if move else '0000'}")
        elif cmd == "quit":
            break
        sys.stdout.flush()


if __name__ == "__main__":
    main()
