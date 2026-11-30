"""Move selection for the computer opponent."""

import random

from game import HEX_DIRECTIONS


def choose_piece_move(game):
    """Prefer moves that bring the computer's pieces together."""
    pieces = [piece for piece in game.pieces if piece["player"] == game.current_player]
    candidates = []
    for piece in pieces:
        for direction in range(len(HEX_DIRECTIONS)):
            destination = game.piece_destination(piece, direction)
            if destination is None:
                continue
            positions = [
                destination if other is piece else (other["q"], other["r"])
                for other in pieces
            ]
            distances = sorted(
                max(abs(a[0] - b[0]), abs(a[1] - b[1]),
                    abs(a[0] + a[1] - b[0] - b[1]))
                for index, a in enumerate(positions)
                for b in positions[index + 1:]
            )
            candidates.append((sum(distances[:2]), piece["id"], direction))
    if not candidates:
        return None
    best_score = min(candidate[0] for candidate in candidates)
    _, piece_id, direction = random.choice(
        [candidate for candidate in candidates if candidate[0] == best_score]
    )
    return piece_id, direction


def choose_disc_move(game):
    """Choose from the legal disc moves computed by the game rules."""
    moves = [
        (source, destination)
        for source, destinations in game.possible_disc_moves().items()
        for destination in destinations
    ]
    if not moves:
        return None
    source, destination = random.choice(moves)
    from_q, from_r = (int(value) for value in source.split(","))
    return from_q, from_r, destination["q"], destination["r"]
