import math
import unittest

from game import Game, HEX_DIRECTIONS


def assert_clear_path(test, path, obstacles):
    test.assertGreaterEqual(len(path), 2)
    for start, end in zip(path, path[1:]):
        dx, dy = end["x"] - start["x"], end["y"] - start["y"]
        length_squared = dx * dx + dy * dy
        test.assertGreater(length_squared, 0)
        for ox, oy in obstacles:
            t = max(0, min(1, ((ox - start["x"]) * dx + (oy - start["y"]) * dy) / length_squared))
            distance = math.hypot(start["x"] + t * dx - ox, start["y"] + t * dy - oy)
            test.assertGreaterEqual(distance + 1e-5, 40 * math.sqrt(3))


class DiscMoveTests(unittest.TestCase):
    def test_disc_animation_follows_board_without_long_detour(self):
        game = Game()
        self.assertTrue(game.move_piece(0, 3)["success"])
        destination = next(
            move for move in game.possible_disc_moves()["2,-1"]
            if (move["q"], move["r"]) == (-3, 1)
        )
        legal_path = destination["path"]
        obstacles = [game.disc_pixel(d["q"], d["r"]) for key, d in game.board.items() if key != "2,-1"]
        animation_path = game.move_disc(2, -1, -3, 1)["path"]
        length = lambda path: sum(
            math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            for a, b in zip(path, path[1:])
        )
        self.assertGreater(len(animation_path), 2)
        self.assertLess(length(animation_path), length(legal_path) * 0.75)
        for start, end in zip(animation_path, animation_path[1:]):
            dx, dy = end["x"] - start["x"], end["y"] - start["y"]
            length_squared = dx * dx + dy * dy
            for x, y in obstacles:
                t = max(0, min(1, ((x - start["x"]) * dx + (y - start["y"]) * dy) / length_squared))
                distance = math.hypot(start["x"] + t * dx - x, start["y"] + t * dy - y)
                self.assertGreaterEqual(distance + 1e-5, 68.9)

    def test_discs_wedged_by_touching_neighbors_are_not_selectable(self):
        game = Game()
        self.assertTrue(game.move_piece(2, 0)["success"])
        self.assertTrue(game.move_disc(2, -1, 2, -3)["success"])
        self.assertTrue(game.move_piece(3, 2)["success"])
        moves = game.get_state()["possibleDiscMoves"]
        self.assertNotIn("1,-1", moves)
        self.assertNotIn("1,-2", moves)
        self.assertTrue(moves)

    def test_formerly_inner_disc_can_move_after_legal_turns(self):
        game = Game()
        self.assertTrue(game.move_piece(0, 3)["success"])
        self.assertTrue(game.move_disc(2, -1, -3, 1)["success"])
        self.assertTrue(game.move_piece(5, 3)["success"])
        self.assertTrue(game.move_disc(2, 0, -2, 3)["success"])
        self.assertTrue(game.move_piece(0, 4)["success"])

        moves = game.get_state()["possibleDiscMoves"]
        self.assertEqual(game.board["1,0"]["type"], "ring1")
        self.assertTrue("1,0" in moves, "A disc's original ring must not restrict its movement")
        self.assertNotIn("-2,3", moves)
        for piece in game.pieces:
            self.assertNotIn(f"{piece['q']},{piece['r']}", moves)

        destination = moves["1,0"][0]
        obstacles = [game.disc_pixel(d["q"], d["r"]) for key, d in game.board.items() if key != "1,0"]
        self.assertEqual(destination["path"][0], dict(zip(("x", "y"), game.disc_pixel(1, 0))))
        self.assertEqual(destination["path"][-1], dict(zip(("x", "y"), game.disc_pixel(destination["q"], destination["r"]))))
        assert_clear_path(self, destination["path"], obstacles)
        self.assertTrue(game.move_disc(1, 0, destination["q"], destination["r"])["success"])

    def test_previously_moved_disc_is_excluded_even_when_reachable(self):
        game = Game()
        game.phase = "disc_selection"
        game.last_moved_disc = "1,1"
        self.assertNotIn("1,1", game.possible_disc_moves())
        game.last_moved_disc = None
        game._disc_moves = None
        self.assertTrue("1,1" in game.possible_disc_moves())

    def test_gap_between_touching_discs_is_blocked(self):
        obstacles = {(1, 1), (2, -1), (1, -2), (-1, -1), (-2, 1), (-1, 2)}
        paths = Game.disc_sliding_paths((0, 0), [(3, 0)], obstacles)
        self.assertIsNone(paths[0])

    def test_opposite_touching_discs_allow_sliding_through_tangent_gap(self):
        obstacles = {(-1, 0), (1, 0)}
        paths = Game.disc_sliding_paths((0, 0), [(1, -2)], obstacles)
        self.assertIsNotNone(paths[0])
        path = [dict(zip(("x", "y"), point)) for point in paths[0]]
        assert_clear_path(self, path, [Game.disc_pixel(*point) for point in obstacles])

    def test_all_neighbor_occupancy_patterns(self):
        neighbors = [(direction["q"], direction["r"]) for direction in HEX_DIRECTIONS]
        for mask in range(64):
            with self.subTest(mask=mask):
                obstacles = {point for index, point in enumerate(neighbors) if mask & (1 << index)}
                path = Game.disc_sliding_paths((0, 0), [(4, 0)], obstacles)[0]
                # The touching neighbors must all fit in a semicircle for
                # the central disc to have any direction in which it can move.
                movable = any(
                    all((index - start) % 6 <= 3
                        for index in range(6) if mask & (1 << index))
                    for start in range(6)
                )
                self.assertEqual(path is not None, movable)
                if path is not None:
                    pixel_path = [dict(zip(("x", "y"), point)) for point in path]
                    assert_clear_path(self, pixel_path, [Game.disc_pixel(*point) for point in obstacles])

    def test_surrounded_disc_cannot_slide_out(self):
        game = Game()
        game.pieces = []
        game.phase = "disc_selection"
        self.assertNotIn("0,0", game.possible_disc_moves())


if __name__ == "__main__":
    unittest.main()
