import asyncio
import random
import string
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from database import (
    init_indexes,
    get_topics,
    get_random_questions,
    save_game,
    get_global_leaderboard,
    get_topic_analytics,
    get_player_history,
    questions_col,
)

app = FastAPI(title="Quiz Arena")
app.mount("/static", StaticFiles(directory="static"), name="static")

QUESTION_TIME = 15  
QUESTIONS_PER_GAME = 10


class Player:
    def __init__(self, name: str, ws: WebSocket):
        self.name = name
        self.ws = ws
        self.score = 0
        self.correct = 0
        self.answered_current = False
        self.last_answer_time: Optional[float] = None


class Room:
    def __init__(self, code: str, host: str, topic: str):
        self.code = code
        self.host = host
        self.topic = topic
        self.players: Dict[str, Player] = {}  
        self.questions: List[dict] = []
        self.current_idx = -1
        self.question_start_ts: Optional[float] = None
        self.state = "lobby"  
        self.current_correct_idx: Optional[int] = None
        self.created_at = datetime.now(timezone.utc)

    async def broadcast(self, message: dict):
        dead = []
        for name, p in self.players.items():
            try:
                await p.ws.send_json(message)
            except Exception:
                dead.append(name)
        for name in dead:
            self.players.pop(name, None)

    def lobby_snapshot(self):
        return {
            "type": "lobby_update",
            "code": self.code,
            "host": self.host,
            "topic": self.topic,
            "players": list(self.players.keys()),
        }


rooms: Dict[str, Room] = {}


def generate_code() -> str:
    while True:
        code = "".join(random.choices(string.ascii_uppercase + string.digits, k=5))
        if code not in rooms:
            return code


@app.on_event("startup")
async def startup():
    await init_indexes()
    count = await questions_col.count_documents({})
    print(f"[STARTUP] {count} questions available in DB")


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html", encoding="utf-8") as f:
        return f.read()


@app.get("/api/topics")
async def api_topics():
    topics = await get_topics()
    return {"topics": ["Mixed"] + sorted(topics)}


@app.get("/api/leaderboard")
async def api_leaderboard():
    return {"leaderboard": await get_global_leaderboard(10)}


@app.get("/api/analytics")
async def api_analytics():
    return {"topics": await get_topic_analytics()}


@app.get("/api/player/{name}")
async def api_player(name: str):
    p = await get_player_history(name)
    if not p:
        raise HTTPException(404, "player not found")
    return p


@app.post("/api/create-room")
async def api_create_room(payload: dict):
    name = payload.get("name", "").strip()
    topic = payload.get("topic", "Mixed").strip()
    if not name:
        raise HTTPException(400, "name required")
    code = generate_code()
    rooms[code] = Room(code=code, host=name, topic=topic)
    return {"code": code}


async def run_game(room: Room):
    """Run the full game loop for a room."""
    room.questions = await get_random_questions(room.topic, QUESTIONS_PER_GAME)
    if len(room.questions) < QUESTIONS_PER_GAME:
        await room.broadcast({"type": "error", "message": "Not enough questions in topic."})
        return

    room.state = "playing"
    await room.broadcast({"type": "game_started", "total": QUESTIONS_PER_GAME})
    await asyncio.sleep(2)

    for idx, q in enumerate(room.questions):
        room.current_idx = idx
        room.current_correct_idx = q["answer"]
        for p in room.players.values():
            p.answered_current = False
            p.last_answer_time = None
        room.question_start_ts = asyncio.get_event_loop().time()

        await room.broadcast({
            "type": "question",
            "index": idx + 1,
            "total": QUESTIONS_PER_GAME,
            "question": q["question"],
            "options": q["options"],
            "duration": QUESTION_TIME,
        })

        for _ in range(QUESTION_TIME * 10):
            if all(p.answered_current for p in room.players.values()) and room.players:
                break
            await asyncio.sleep(0.1)

        
        scoreboard = sorted(
            [{"name": p.name, "score": p.score} for p in room.players.values()],
            key=lambda x: -x["score"],
        )
        await room.broadcast({
            "type": "answer_result",
            "correct_index": q["answer"],
            "scoreboard": scoreboard,
        })
        await asyncio.sleep(4)

    # finished
    room.state = "finished"
    final = sorted(
        [
            {"name": p.name, "score": p.score, "correct": p.correct}
            for p in room.players.values()
        ],
        key=lambda x: -x["score"],
    )
    for rank, entry in enumerate(final, start=1):
        entry["rank"] = rank

    await room.broadcast({"type": "game_over", "final": final})

    
    await save_game({
        "room_code": room.code,
        "topic": room.topic,
        "host": room.host,
        "num_questions": QUESTIONS_PER_GAME,
        "players": final,
        "ended_at": datetime.now(timezone.utc),
    })


def calculate_points(elapsed: float, total: float) -> int:
    """Speed-based scoring: faster correct answers earn more (max 1000)."""
    elapsed = max(0.0, min(elapsed, total))
    return int(500 + 500 * (1 - elapsed / total))



@app.websocket("/ws/{code}/{name}")
async def ws_endpoint(websocket: WebSocket, code: str, name: str):
    await websocket.accept()
    code = code.upper()
    name = name.strip()[:20]

    room = rooms.get(code)
    if not room:
        await websocket.send_json({"type": "error", "message": "Room not found."})
        await websocket.close()
        return
    if room.state != "lobby":
        await websocket.send_json({"type": "error", "message": "Game already in progress."})
        await websocket.close()
        return
    if name in room.players:
        await websocket.send_json({"type": "error", "message": "Name taken in this room."})
        await websocket.close()
        return

    room.players[name] = Player(name, websocket)
    await room.broadcast(room.lobby_snapshot())

    try:
        while True:
            data = await websocket.receive_json()
            mtype = data.get("type")

            if mtype == "start_game":
                if name != room.host:
                    await websocket.send_json({"type": "error", "message": "Only host can start."})
                    continue
                if len(room.players) < 1:
                    continue
                asyncio.create_task(run_game(room))

            elif mtype == "submit_answer":
                if room.state != "playing":
                    continue
                p = room.players.get(name)
                if not p or p.answered_current:
                    continue
                p.answered_current = True
                elapsed = asyncio.get_event_loop().time() - (room.question_start_ts or 0)
                p.last_answer_time = elapsed
                chosen = data.get("choice", -1)
                if chosen == room.current_correct_idx:
                    pts = calculate_points(elapsed, QUESTION_TIME)
                    p.score += pts
                    p.correct += 1
                    await websocket.send_json({"type": "answer_ack", "correct": True, "points": pts})
                else:
                    await websocket.send_json({"type": "answer_ack", "correct": False, "points": 0})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[WS] error for {name}: {e}")
    finally:
        room.players.pop(name, None)
        if room.state == "lobby":
            await room.broadcast(room.lobby_snapshot())
        if not room.players and room.state != "playing":
            rooms.pop(code, None)
