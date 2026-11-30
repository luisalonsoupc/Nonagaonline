"""
Flask server for Nonagaonline
Handles WebSocket connections and game sessions
"""

from flask import Flask, render_template, jsonify, request
from flask_socketio import SocketIO, emit, join_room, leave_room
import uuid
from threading import Lock
from ai import choose_disc_move, choose_piece_move
from game import Game

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["SECRET_KEY"] = "your-secret-key-change-in-production"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# Game sessions storage
game_sessions = {}

# Player to room mapping
player_to_room = {}
sessions_lock = Lock()


def open_games():
    return [
        game_id for game_id, session in game_sessions.items()
        if session["player2"] is None and not session["is_ai"]
    ]


def broadcast_open_games():
    socketio.emit("OPEN_GAMES", {"games": open_games()}, room="lobby")


def generate_game_id():
    """Generate unique game ID"""
    return str(uuid.uuid4())[:8].upper()


def player_name(data):
    name = data.get("playerName") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
        emit("ERROR", {"message": "Enter a player name of 1 to 40 characters"})
        return None
    return name.strip()


def session_state(session):
    state = session["game"].get_state()
    state["playerNames"] = {
        session["player1_color"]: session["player1_name"],
        session["player2_color"]: session["player2_name"],
    }
    state["isAiGame"] = session["is_ai"]
    return state


@app.route("/")
def index():
    """Serve main page"""
    return render_template("index.html")


@app.route("/api/game/<game_id>", methods=["GET"])
def get_game_state(game_id):
    """Get game state via REST API"""
    if game_id not in game_sessions:
        return jsonify({"error": "Game not found"}), 404

    session = game_sessions[game_id]
    return jsonify(session_state(session))


@socketio.on("connect")
def on_connect():
    """Handle client connection"""
    join_room("lobby")
    print(f"Client connected: {request.sid}")


@socketio.on("GET_OPEN_GAMES")
def on_get_open_games(data):
    """Send the current list of games waiting for an opponent."""
    with sessions_lock:
        emit("OPEN_GAMES", {"games": open_games()})


@socketio.on("disconnect")
def on_disconnect():
    """Handle client disconnection"""
    sid = request.sid
    with sessions_lock:
        game_id = player_to_room.pop(sid, None)
        if game_id is not None:
            session = game_sessions.get(game_id)
            leave_room(game_id)
            if session and session["player1"] == sid and session["player2"] is None:
                del game_sessions[game_id]
                broadcast_open_games()
            elif session:
                socketio.emit("OPPONENT_DISCONNECTED", room=game_id)
                other_sid = session["player2"] if session["player1"] == sid else session["player1"]
                player_to_room.pop(other_sid, None)
                del game_sessions[game_id]
    print(f"Client disconnected: {sid}")


@socketio.on("CREATE_GAME")
def on_create_game(data):
    """Create a new game"""
    name = player_name(data)
    if name is None:
        return
    opponent = data.get("opponent", "player")
    if opponent not in ("player", "ai"):
        emit("ERROR", {"message": "Invalid opponent"})
        return
    player_color = data.get("playerColor", "red") if opponent == "ai" else "red"
    if player_color not in ("red", "black"):
        emit("ERROR", {"message": "Invalid player color"})
        return
    opponent_color = "black" if player_color == "red" else "red"
    with sessions_lock:
        if request.sid in player_to_room:
            emit("ERROR", {"message": "Already in a game"})
            return
        game_id = generate_game_id()
        while game_id in game_sessions:
            game_id = generate_game_id()
        game = Game()

        session = {
            "game": game,
            "player1": request.sid,
            "player1_color": player_color,
            "player1_name": name,
            "player2": None,
            "player2_color": opponent_color,
            "player2_name": "AI" if opponent == "ai" else None,
            "is_ai": opponent == "ai",
            "lock": Lock(),
        }
        game_sessions[game_id] = session

        player_to_room[request.sid] = game_id
        join_room(game_id)
        leave_room("lobby")
        emit(
            "GAME_CREATED",
            {
                "gameId": game_id,
                "playerColor": player_color,
                "state": session_state(session),
            },
        )
        broadcast_open_games()
    if session["is_ai"] and game.current_player == opponent_color:
        socketio.start_background_task(play_ai_turn, session, game_id)
    print(f"Game created: {game_id}")


@socketio.on("JOIN_GAME")
def on_join_game(data):
    """Join an existing game"""
    name = player_name(data)
    if name is None:
        return
    game_id = data.get("gameId")

    with sessions_lock:
        if request.sid in player_to_room:
            emit("ERROR", {"message": "Already in a game"})
            return
        if game_id not in game_sessions:
            emit("ERROR", {"message": "Game not found"})
            return

        session = game_sessions[game_id]
        if session["player2"] is not None or session["is_ai"]:
            emit("ERROR", {"message": "Game is full"})
            return

        session["player2"] = request.sid
        session["player2_name"] = name
        player_to_room[request.sid] = game_id
        join_room(game_id)
        leave_room("lobby")

        state = session_state(session)
        socketio.emit("PLAYER_JOINED", {"state": state}, room=game_id)
        emit(
            "GAME_JOINED",
            {
                "gameId": game_id,
                "playerColor": "black",
                "state": state,
            },
        )
        broadcast_open_games()

    print(f"Player joined game: {game_id}")


@socketio.on("MOVE_PIECE")
def on_move_piece(data):
    """Handle piece movement"""
    sid = request.sid
    if sid not in player_to_room:
        emit("ERROR", {"message": "Not in a game"})
        return

    game_id = player_to_room[sid]
    if game_id not in game_sessions:
        emit("ERROR", {"message": "Game not found"})
        return

    session = game_sessions[game_id]
    game = session["game"]

    piece_id = data.get("pieceId")
    direction = data.get("direction")

    with session["lock"]:
        player_color = (
            session["player1_color"] if sid == session["player1"]
            else session["player2_color"] if sid == session["player2"]
            else None
        )
        if session["player2"] is None and not session["is_ai"]:
            emit("ERROR", {"message": "Waiting for opponent"})
            return
        if player_color != game.current_player:
            emit("ERROR", {"message": "Not your turn"})
            return

        result = game.move_piece(piece_id, direction)
        if not result["success"]:
            emit("ERROR", {"message": result["error"]})
            return

        broadcast_game_state(session, game_id, {"type": "PIECE_MOVED", "pieceId": piece_id})


@socketio.on("MOVE_DISC")
def on_move_disc(data):
    """Move a disc and finish the current player's turn."""
    sid = request.sid
    game_id = player_to_room.get(sid)
    if game_id not in game_sessions:
        emit("ERROR", {"message": "Not in a game"})
        return

    session = game_sessions[game_id]
    with session["lock"]:
        game = session["game"]
        player_color = (
            session["player1_color"] if sid == session["player1"]
            else session["player2_color"] if sid == session["player2"]
            else None
        )
        if (session["player2"] is None and not session["is_ai"]) or player_color != game.current_player:
            emit("ERROR", {"message": "Not your turn"})
            return
        result = game.move_disc(data.get("fromQ"), data.get("fromR"), data.get("toQ"), data.get("toR"))
        if not result["success"]:
            emit("ERROR", {"message": result["error"]})
            return
        broadcast_game_state(session, game_id, {
            "type": "DISC_MOVED",
            "from": {"q": data["fromQ"], "r": data["fromR"]},
            "to": {"q": data["toQ"], "r": data["toR"]},
            "path": result["path"],
        })
        if (session["is_ai"] and game.game_state == "active" and
                game.current_player == session["player2_color"]):
            socketio.start_background_task(play_ai_turn, session, game_id)


@socketio.on("END_TURN")
def on_end_turn(data):
    """Reject attempts to skip a turn."""
    emit("ERROR", {"message": "Move a piece and a disc to finish your turn"})


def broadcast_game_state(session, game_id, action):
    """Broadcast game state to both players"""
    state = session_state(session)
    socketio.emit(
        "STATE_UPDATE",
        {"action": action, "state": state},
        room=game_id,
    )


def play_ai_turn(session, game_id):
    """Play one computer turn using the same game rules as a human."""
    with session["lock"]:
        with sessions_lock:
            if game_sessions.get(game_id) is not session:
                return
        game = session["game"]
        if game.game_state != "active" or game.current_player != session["player2_color"]:
            return

        move = choose_piece_move(game)
        if move is None:
            ai_error(game_id, "AI has no legal piece move")
            return
        piece_id, direction = move
        result = game.move_piece(piece_id, direction)
        if not result["success"]:
            ai_error(game_id, result["error"])
            return
        broadcast_game_state(session, game_id, {"type": "PIECE_MOVED", "pieceId": piece_id})
        if game.game_state != "active":
            return

        move = choose_disc_move(game)
        if move is None:
            ai_error(game_id, "AI has no legal disc move")
            return
        from_q, from_r, to_q, to_r = move
        result = game.move_disc(from_q, from_r, to_q, to_r)
        if not result["success"]:
            ai_error(game_id, result["error"])
            return
        broadcast_game_state(session, game_id, {
            "type": "DISC_MOVED",
            "from": {"q": from_q, "r": from_r},
            "to": {"q": to_q, "r": to_r},
            "path": result["path"],
        })


def ai_error(game_id, message):
    app.logger.error("AI game %s: %s", game_id, message)
    socketio.emit("ERROR", {"message": f"AI could not complete its turn: {message}"}, room=game_id)


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)
