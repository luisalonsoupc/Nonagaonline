"""
Game logic for Nonagaonline
Abstract strategy game for 2 players with hexagonal board
"""

from collections import deque
import heapq
from itertools import combinations
import math

HEX_DIRECTIONS = [
    {"q": 1, "r": 0},      # Right
    {"q": 1, "r": -1},     # Top-right
    {"q": 0, "r": -1},     # Top-left
    {"q": -1, "r": 0},     # Left
    {"q": -1, "r": 1},     # Bottom-left
    {"q": 0, "r": 1},      # Bottom-right
]


class Game:
    def __init__(self):
        self.board = self.initialize_board()
        self.pieces = self.initialize_pieces()
        self.current_player = "red"
        self.game_state = "active"  # active, won, draw
        self.winner = None
        self.move_history = []
        self.last_moved_disc = None
        self.phase = "piece_selection"
        self._disc_moves = None

    def initialize_board(self):
        """Initialize hexagonal board with 19 positions"""
        discs = {}
        disc_id = 0

        # Center disc
        discs["0,0"] = {"id": disc_id, "q": 0, "r": 0, "type": "center"}
        disc_id += 1

        # 6 ring 1 positions
        for direction in HEX_DIRECTIONS:
            q, r = direction["q"], direction["r"]
            discs[f"{q},{r}"] = {"id": disc_id, "q": q, "r": r, "type": "ring1"}
            disc_id += 1

        # 12 ring 2 positions (outer edge)
        ring2_positions = [
            {"q": 2, "r": 0},
            {"q": 2, "r": -1},
            {"q": 2, "r": -2},
            {"q": 1, "r": -2},
            {"q": 0, "r": -2},
            {"q": -1, "r": -1},
            {"q": -2, "r": 0},
            {"q": -2, "r": 1},
            {"q": -2, "r": 2},
            {"q": -1, "r": 2},
            {"q": 0, "r": 2},
            {"q": 1, "r": 1},
        ]

        for pos in ring2_positions:
            q, r = pos["q"], pos["r"]
            discs[f"{q},{r}"] = {"id": disc_id, "q": q, "r": r, "type": "ring2"}
            disc_id += 1

        return discs

    def initialize_pieces(self):
        """Initialize player pieces at alternating corners"""
        # 6 corners of the hexagonal board, interleaved: red, black, red, black, red, black
        corners = [
            {"q": 2, "r": -2, "player": "red"},      # Top-right - red
            {"q": 0, "r": -2, "player": "black"},    # Top - black
            {"q": -2, "r": 0, "player": "red"},      # Left - red
            {"q": -2, "r": 2, "player": "black"},    # Bottom-left - black
            {"q": 0, "r": 2, "player": "red"},       # Bottom - red
            {"q": 2, "r": 0, "player": "black"},     # Right - black
        ]

        pieces = []
        for idx, corner in enumerate(corners):
            pieces.append({
                "id": idx,
                "player": corner["player"],
                "q": corner["q"],
                "r": corner["r"],
            })

        return pieces

    def move_piece(self, piece_id, direction):
        """Move a piece in a direction until it hits obstacle"""
        if self.game_state != "active":
            return {"success": False, "error": "Game is over"}
        if self.phase != "piece_selection":
            return {"success": False, "error": "Move a disc to finish your turn"}

        piece = None
        for p in self.pieces:
            if p["id"] == piece_id:
                piece = p
                break

        if not piece:
            return {"success": False, "error": "Piece not found"}

        if piece["player"] != self.current_player:
            return {"success": False, "error": "Not your piece"}

        if type(direction) is not int or direction < 0 or direction >= 6:
            return {"success": False, "error": "Invalid direction"}

        destination = self.piece_destination(piece, direction)
        if destination is None:
            return {"success": False, "error": "No valid moves in this direction"}

        piece["q"], piece["r"] = destination
        self._disc_moves = None
        if not self.check_win_condition():
            self.phase = "disc_selection"
        return {"success": True}

    def piece_destination(self, piece, direction):
        """Return the stopping position for a piece, or None if blocked."""
        dir_obj = HEX_DIRECTIONS[direction]
        q, r = piece["q"], piece["r"]
        while True:
            next_q, next_r = q + dir_obj["q"], r + dir_obj["r"]
            if f"{next_q},{next_r}" not in self.board or any(
                p["q"] == next_q and p["r"] == next_r for p in self.pieces
            ):
                break
            q, r = next_q, next_r
        return None if (q, r) == (piece["q"], piece["r"]) else (q, r)

    def move_disc(self, from_q, from_r, to_q, to_r):
        """Move a disc on the board"""
        if self.game_state != "active":
            return {"success": False, "error": "Game is over"}
        if self.phase != "disc_selection":
            return {"success": False, "error": "Move a piece first"}
        if any(type(value) is not int for value in (from_q, from_r, to_q, to_r)):
            return {"success": False, "error": "Invalid disc position"}

        from_key = f"{from_q},{from_r}"
        to_key = f"{to_q},{to_r}"
        moves = self.possible_disc_moves()
        destination = next(
            (move for move in moves.get(from_key, []) if move["q"] == to_q and move["r"] == to_r),
            None,
        )
        if destination is None:
            return {"success": False, "error": "Invalid disc move"}

        obstacles = [
            self.disc_pixel(disc["q"], disc["r"])
            for key, disc in self.board.items() if key != from_key
        ]
        animation_path = self.disc_animation_path(destination["path"], obstacles)

        # Move the disc
        moved_disc = self.board[from_key]
        del self.board[from_key]
        moved_disc["q"] = to_q
        moved_disc["r"] = to_r
        self.board[to_key] = moved_disc

        self.last_moved_disc = to_key
        self._disc_moves = None
        self.end_turn()
        return {"success": True, "path": animation_path}

    def possible_disc_moves(self):
        """Find movable discs and empty positions touching two remaining discs."""
        if self._disc_moves is not None:
            return self._disc_moves
        moves = {}
        occupied = {(piece["q"], piece["r"]) for piece in self.pieces}
        for from_key, disc in self.board.items():
            if from_key == self.last_moved_disc or (disc["q"], disc["r"]) in occupied:
                continue
            remaining = {key for key in self.board if key != from_key}
            candidates = set()
            for key in remaining:
                q, r = (int(value) for value in key.split(","))
                for neighbor in self.get_adjacent_positions(q, r):
                    target = (neighbor["q"], neighbor["r"])
                    target_key = f"{target[0]},{target[1]}"
                    if target_key not in self.board:
                        candidates.add(target)
            candidates_with_neighbors = []
            for q, r in sorted(candidates):
                touching = sum(
                    f"{neighbor['q']},{neighbor['r']}" in remaining
                    for neighbor in self.get_adjacent_positions(q, r)
                )
                if touching >= 2:
                    candidates_with_neighbors.append((q, r))
            obstacles = {(self.board[key]["q"], self.board[key]["r"]) for key in remaining}
            paths = self.disc_sliding_paths(
                (disc["q"], disc["r"]),
                candidates_with_neighbors,
                obstacles,
            )
            destinations = [
                {"q": q, "r": r, "path": [{"x": x, "y": y} for x, y in path]}
                for (q, r), path in zip(candidates_with_neighbors, paths) if path is not None
            ]
            if destinations:
                moves[from_key] = destinations
        self._disc_moves = moves
        return moves

    @staticmethod
    def disc_pixel(q, r):
        return (60 * q, 40 * math.sqrt(3) * (r + q / 2))

    @staticmethod
    def disc_animation_path(legal_path, obstacles):
        """Find a short visual path close to the rendered discs."""
        clearance = 68.9
        clearance_squared = clearance ** 2
        sides = 72
        radius = (clearance + 0.01) / math.cos(math.pi / sides)
        points = [(point["x"], point["y"]) for point in legal_path]
        for ox, oy in obstacles:
            for index in range(sides):
                angle = 2 * math.pi * index / sides
                point = (ox + radius * math.cos(angle), oy + radius * math.sin(angle))
                if all((point[0] - x) ** 2 + (point[1] - y) ** 2 >= clearance_squared
                       for x, y in obstacles):
                    points.append(point)

        def segment_clear(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length_squared = dx * dx + dy * dy
            for x, y in obstacles:
                if (x < min(a[0], b[0]) - clearance or x > max(a[0], b[0]) + clearance or
                        y < min(a[1], b[1]) - clearance or y > max(a[1], b[1]) + clearance):
                    continue
                t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / length_squared))
                if (a[0] + t * dx - x) ** 2 + (a[1] + t * dy - y) ** 2 < clearance_squared:
                    return False
            return True

        distances = [math.inf] * len(points)
        distances[0] = 0
        previous = [None] * len(points)
        queue = [(0, 0)]
        target = len(legal_path) - 1
        while queue:
            distance, index = heapq.heappop(queue)
            if distance != distances[index]:
                continue
            if index == target:
                break
            for next_index, point in enumerate(points):
                if next_index == index:
                    continue
                length = math.hypot(point[0] - points[index][0], point[1] - points[index][1])
                next_distance = distance + length
                if length and next_distance < distances[next_index] and segment_clear(points[index], point):
                    distances[next_index] = next_distance
                    previous[next_index] = index
                    heapq.heappush(queue, (next_distance, next_index))

        if math.isinf(distances[target]):
            raise RuntimeError("Could not construct a disc animation path")
        path = []
        index = target
        while index is not None:
            path.append({"x": points[index][0], "y": points[index][1]})
            index = previous[index]
        return list(reversed(path))

    @staticmethod
    def disc_sliding_paths(start, targets, obstacles):
        """Find collision-free paths assuming neighboring board discs touch."""
        if not targets:
            return []

        centers = [Game.disc_pixel(*point) for point in sorted(obstacles)]
        endpoints = [Game.disc_pixel(*start)] + [Game.disc_pixel(*target) for target in targets]
        diameter = 40 * math.sqrt(3)
        clearance_squared = diameter ** 2
        tolerance = clearance_squared * 1e-10
        all_points = endpoints + centers
        left = min(point[0] for point in all_points) - 2 * diameter
        right = max(point[0] for point in all_points) + 2 * diameter
        top = min(point[1] for point in all_points) - 2 * diameter
        bottom = max(point[1] for point in all_points) + 2 * diameter

        def distance_squared(a, b):
            return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2

        nodes = []
        node_indices = {}

        def add_node(point):
            if any(distance_squared(point, center) < clearance_squared - tolerance for center in centers):
                return None
            key = (round(point[0], 7), round(point[1], 7))
            if key not in node_indices:
                node_indices[key] = len(nodes)
                nodes.append(point)
            return node_indices[key]

        endpoint_indices = [add_node(point) for point in endpoints]
        for point in ((left, top), (left, bottom), (right, top), (right, bottom)):
            add_node(point)

        # The free portions of the Voronoi diagram are a roadmap for moving
        # around equal-sized discs, including passages that are exactly tangent.
        def add_voronoi_node(point, center):
            if not (left - 1e-7 <= point[0] <= right + 1e-7 and
                    top - 1e-7 <= point[1] <= bottom + 1e-7):
                return
            radius_squared = distance_squared(point, center)
            if all(distance_squared(point, other) >= radius_squared - tolerance for other in centers):
                add_node(point)

        for a, b, c in combinations(centers, 3):
            bx, by = b[0] - a[0], b[1] - a[1]
            cx, cy = c[0] - a[0], c[1] - a[1]
            determinant = 2 * (bx * cy - by * cx)
            if abs(determinant) < 1e-8:
                continue
            b2, c2 = bx * bx + by * by, cx * cx + cy * cy
            point = (a[0] + (b2 * cy - c2 * by) / determinant,
                     a[1] + (bx * c2 - cx * b2) / determinant)
            add_voronoi_node(point, a)

        for a, b in combinations(centers, 2):
            nx, ny = b[0] - a[0], b[1] - a[1]
            midpoint = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if abs(ny) > 1e-8:
                for x in (left, right):
                    add_voronoi_node((x, midpoint[1] - nx * (x - midpoint[0]) / ny), a)
            if abs(nx) > 1e-8:
                for y in (top, bottom):
                    add_voronoi_node((midpoint[0] - ny * (y - midpoint[1]) / nx, y), a)

        # Connect an endpoint inside a Voronoi cell to its boundary by moving
        # directly away from the nearest obstacle.
        for point in endpoints:
            if not centers:
                break
            nearest = min(centers, key=lambda center: distance_squared(point, center))
            vx, vy = point[0] - nearest[0], point[1] - nearest[1]
            if abs(vx) + abs(vy) < 1e-8:
                continue
            limits = []
            if vx > 1e-8:
                limits.append((right - point[0]) / vx)
            elif vx < -1e-8:
                limits.append((left - point[0]) / vx)
            if vy > 1e-8:
                limits.append((bottom - point[1]) / vy)
            elif vy < -1e-8:
                limits.append((top - point[1]) / vy)
            for other in centers:
                slope = 2 * (vx * (nearest[0] - other[0]) + vy * (nearest[1] - other[1]))
                if slope < -1e-8:
                    difference = distance_squared(point, other) - distance_squared(point, nearest)
                    limits.append(max(0, difference / -slope))
            distance = min(limits)
            add_node((point[0] + distance * vx, point[1] + distance * vy))

        def segment_clear(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length_squared = dx * dx + dy * dy
            for x, y in centers:
                t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / length_squared))
                if (a[0] + t * dx - x) ** 2 + (a[1] + t * dy - y) ** 2 < clearance_squared - tolerance:
                    return False
            return True

        if endpoint_indices[0] is None:
            return [None] * len(targets)
        previous = {endpoint_indices[0]: None}
        queue = deque([endpoint_indices[0]])
        remaining = {index for index in endpoint_indices[1:] if index is not None}
        while queue and remaining:
            index = queue.popleft()
            remaining.discard(index)
            for next_index, point in enumerate(nodes):
                if next_index not in previous and segment_clear(nodes[index], point):
                    previous[next_index] = index
                    queue.append(next_index)

        paths = []
        for index in endpoint_indices[1:]:
            if index not in previous:
                paths.append(None)
                continue
            path = []
            while index is not None:
                path.append(nodes[index])
                index = previous[index]
            paths.append(list(reversed(path)))
        return paths

    def get_adjacent_positions(self, q, r):
        """Get adjacent hexagonal positions"""
        return [{"q": q + d["q"], "r": r + d["r"]} for d in HEX_DIRECTIONS]

    def check_win_condition(self):
        """Check if any player has won"""
        for player in ["red", "black"]:
            player_pieces = [p for p in self.pieces if p["player"] == player]

            if len(player_pieces) != 3:
                continue

            p1, p2, p3 = player_pieces[0], player_pieces[1], player_pieces[2]

            # Three pieces form a connected group when at least two pairs touch.
            if sum((
                self.are_connected(p1, p2),
                self.are_connected(p2, p3),
                self.are_connected(p1, p3),
            )) >= 2:
                self.game_state = "won"
                self.winner = player
                return True

        return False

    def are_connected(self, piece1, piece2):
        """Check if two pieces are adjacent"""
        distance = max(
            abs(piece1["q"] - piece2["q"]),
            abs(piece1["r"] - piece2["r"]),
            abs((piece1["q"] + piece1["r"]) - (piece2["q"] + piece2["r"])),
        )
        return distance == 1

    def end_turn(self):
        """End turn and switch player"""
        self.check_win_condition()
        if self.game_state == "active":
            self.current_player = "black" if self.current_player == "red" else "red"
        self.phase = "piece_selection"

    def get_state(self):
        """Get complete game state"""
        possible_moves = {}
        if self.game_state == "active" and self.phase == "piece_selection":
            for piece in self.pieces:
                if piece["player"] != self.current_player:
                    continue
                moves = []
                for direction in range(len(HEX_DIRECTIONS)):
                    destination = self.piece_destination(piece, direction)
                    if destination is not None:
                        moves.append({"q": destination[0], "r": destination[1], "direction": direction})
                possible_moves[piece["id"]] = moves
        return {
            "board": self.board,
            "pieces": self.pieces,
            "currentPlayer": self.current_player,
            "gameState": self.game_state,
            "winner": self.winner,
            "moveHistory": self.move_history,
            "possibleMoves": possible_moves,
            "phase": self.phase,
            "possibleDiscMoves": (
                self.possible_disc_moves()
                if self.game_state == "active" and self.phase == "disc_selection"
                else {}
            ),
        }
