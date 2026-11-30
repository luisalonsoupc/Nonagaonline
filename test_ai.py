import time
import unittest
from unittest.mock import patch

from socketio.packet import Packet

from ai import choose_piece_move
from app import app, game_sessions, play_ai_turn, socketio
from game import Game


def events(client, name):
    return [event["args"][0] for event in client.get_received() if event["name"] == name]


class AiGameTests(unittest.TestCase):
    def setUp(self):
        self.clients = []
        # Flask-SocketIO 5.3.5's test client only intercepts _send_packet,
        # while python-socketio 5.10.0 sends callback-free events via Engine.IO.
        patcher = patch.object(
            socketio.server, "_send_eio_packet",
            side_effect=lambda sid, packet: socketio.server._send_packet(
                sid, Packet(encoded_packet=packet.data)
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        for client in self.clients:
            if client.is_connected():
                client.disconnect()

    def client(self):
        client = socketio.test_client(app)
        self.clients.append(client)
        client.get_received()
        return client

    def create_ai_game(self, client):
        client.emit("CREATE_GAME", {"playerName": "Alice", "opponent": "ai"})
        return events(client, "GAME_CREATED")[0]

    def test_ai_game_starts_privately_and_cannot_be_joined(self):
        player = self.client()
        observer = self.client()
        created = self.create_ai_game(player)
        self.assertTrue(created["state"]["isAiGame"])
        self.assertEqual(created["state"]["playerNames"], {"red": "Alice", "black": "AI"})
        self.assertEqual(created["state"]["currentPlayer"], "red")
        observer.emit("GET_OPEN_GAMES", {})
        self.assertNotIn(created["gameId"], events(observer, "OPEN_GAMES")[-1]["games"])
        observer.emit("JOIN_GAME", {"gameId": created["gameId"], "playerName": "Bob"})
        self.assertEqual(events(observer, "ERROR")[0]["message"], "Game is full")
        player.disconnect()
        self.assertNotIn(created["gameId"], game_sessions)

    def test_black_player_gets_ai_opening_and_can_play(self):
        player = self.client()
        player.emit("CREATE_GAME", {
            "playerName": "Alice", "opponent": "ai", "playerColor": "black",
        })
        received = []
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            received.extend(player.get_received())
            if sum(event["name"] == "STATE_UPDATE" for event in received) >= 2:
                break
            time.sleep(0.05)

        created = next(event["args"][0] for event in received if event["name"] == "GAME_CREATED")
        updates = [event["args"][0] for event in received if event["name"] == "STATE_UPDATE"]
        self.assertEqual(received[0]["name"], "GAME_CREATED")
        self.assertEqual(created["playerColor"], "black")
        self.assertEqual(created["state"]["playerNames"], {"red": "AI", "black": "Alice"})
        self.assertEqual(created["state"]["currentPlayer"], "red")
        self.assertEqual([update["action"]["type"] for update in updates],
                         ["PIECE_MOVED", "DISC_MOVED"])
        self.assertEqual(updates[0]["state"]["currentPlayer"], "red")
        self.assertEqual(updates[1]["state"]["currentPlayer"], "black")

        state = updates[-1]["state"]
        piece_id, moves = next((piece_id, moves) for piece_id, moves in state["possibleMoves"].items() if moves)
        player.emit("MOVE_PIECE", {"pieceId": int(piece_id), "direction": moves[0]["direction"]})
        state = events(player, "STATE_UPDATE")[0]["state"]
        source, destinations = next(iter(state["possibleDiscMoves"].items()))
        from_q, from_r = map(int, source.split(","))
        destination = destinations[0]
        player.emit("MOVE_DISC", {
            "fromQ": from_q, "fromR": from_r,
            "toQ": destination["q"], "toR": destination["r"],
        })
        updates = []
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            updates.extend(events(player, "STATE_UPDATE"))
            if len(updates) >= 3 or (len(updates) >= 2 and updates[-1]["state"]["gameState"] == "won"):
                break
            time.sleep(0.05)
        self.assertEqual(updates[0]["action"]["type"], "DISC_MOVED")
        self.assertEqual(updates[1]["action"]["type"], "PIECE_MOVED")
        self.assertEqual(updates[1]["state"]["currentPlayer"], "red")
        if updates[-1]["state"]["gameState"] == "won":
            self.assertEqual(updates[-1]["state"]["winner"], "red")
        else:
            self.assertEqual(updates[2]["action"]["type"], "DISC_MOVED")
            self.assertEqual(updates[2]["state"]["currentPlayer"], "black")

    def test_invalid_ai_color_is_rejected(self):
        player = self.client()
        player.emit("CREATE_GAME", {
            "playerName": "Alice", "opponent": "ai", "playerColor": "green",
        })
        self.assertEqual(events(player, "ERROR")[0]["message"], "Invalid player color")

    def test_ai_completes_both_moves_and_returns_turn(self):
        player = self.client()
        created = self.create_ai_game(player)
        state = created["state"]
        piece_id, moves = next((piece_id, moves) for piece_id, moves in state["possibleMoves"].items() if moves)
        piece_id = int(piece_id)
        player.emit("MOVE_PIECE", {"pieceId": piece_id, "direction": moves[0]["direction"]})
        state = events(player, "STATE_UPDATE")[0]["state"]
        source, destinations = next(iter(state["possibleDiscMoves"].items()))
        from_q, from_r = map(int, source.split(","))
        destination = destinations[0]
        player.emit("MOVE_DISC", {
            "fromQ": from_q, "fromR": from_r,
            "toQ": destination["q"], "toR": destination["r"],
        })
        updates = []
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            updates.extend(events(player, "STATE_UPDATE"))
            if len(updates) >= 3:
                break
            time.sleep(0.05)
        self.assertEqual([update["action"]["type"] for update in updates],
                         ["DISC_MOVED", "PIECE_MOVED", "DISC_MOVED"])
        self.assertEqual(updates[1]["state"]["currentPlayer"], "black")
        self.assertEqual(updates[1]["state"]["phase"], "disc_selection")
        self.assertEqual(updates[2]["state"]["currentPlayer"], "red")
        self.assertEqual(updates[2]["state"]["phase"], "piece_selection")
        self.assertTrue(updates[2]["action"]["path"])
        self.assertNotEqual(updates[1]["action"]["pieceId"], piece_id)
        self.assertNotEqual(updates[2]["action"]["from"], updates[0]["action"]["to"])

    def test_ai_takes_winning_move(self):
        game = Game()
        game.current_player = "black"
        for piece, position in zip(
            game.pieces, [(2, -2), (0, 0), (-2, 0), (1, 0), (2, 0), (0, 2)]
        ):
            piece["q"], piece["r"] = position
        piece_id, direction = choose_piece_move(game)
        self.assertTrue(game.move_piece(piece_id, direction)["success"])
        self.assertEqual(game.game_state, "won")
        self.assertEqual(game.winner, "black")

    def test_human_win_does_not_schedule_ai(self):
        player = self.client()
        created = self.create_ai_game(player)
        game = game_sessions[created["gameId"]]["game"]
        for piece, position in zip(
            game.pieces, [(0, 0), (2, -2), (1, 0), (-2, 0), (0, 2), (2, 0)]
        ):
            piece["q"], piece["r"] = position
        with patch.object(socketio, "start_background_task") as start:
            player.emit("MOVE_PIECE", {"pieceId": 4, "direction": 2})
            state = events(player, "STATE_UPDATE")[0]["state"]
            self.assertEqual(state["winner"], "red")
            start.assert_not_called()

    def test_ai_win_ends_without_moving_a_disc(self):
        player = self.client()
        created = self.create_ai_game(player)
        session = game_sessions[created["gameId"]]
        game = session["game"]
        game.current_player = "black"
        for piece, position in zip(
            game.pieces, [(2, -2), (0, 0), (-2, 0), (1, 0), (2, 0), (0, 2)]
        ):
            piece["q"], piece["r"] = position
        play_ai_turn(session, created["gameId"])
        updates = events(player, "STATE_UPDATE")
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["action"]["type"], "PIECE_MOVED")
        self.assertEqual(updates[0]["state"]["winner"], "black")

    def test_human_cannot_move_for_ai(self):
        player = self.client()
        created = self.create_ai_game(player)
        game = game_sessions[created["gameId"]]["game"]
        game.current_player = "black"
        player.emit("MOVE_PIECE", {"pieceId": 1, "direction": 0})
        self.assertEqual(events(player, "ERROR")[0]["message"], "Not your turn")

    def test_multiplayer_still_waits_and_joins(self):
        red = self.client()
        black = self.client()
        red.emit("CREATE_GAME", {"playerName": "Alice"})
        created = events(red, "GAME_CREATED")[0]
        self.assertFalse(created["state"]["isAiGame"])
        red.emit("MOVE_PIECE", {"pieceId": 0, "direction": 3})
        self.assertEqual(events(red, "ERROR")[0]["message"], "Waiting for opponent")
        black.emit("JOIN_GAME", {"gameId": created["gameId"], "playerName": "Bob"})
        self.assertEqual(events(black, "GAME_JOINED")[0]["playerColor"], "black")
        red.emit("MOVE_PIECE", {"pieceId": 0, "direction": 3})
        self.assertEqual(events(red, "STATE_UPDATE")[0]["state"]["phase"], "disc_selection")
        self.assertEqual(events(black, "STATE_UPDATE")[0]["state"]["phase"], "disc_selection")


if __name__ == "__main__":
    unittest.main()
