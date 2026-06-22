# 🎮 QUIZ ARENA

> Real-time multiplayer quiz game built with **FastAPI + WebSockets + MongoDB**.

A multiplayer trivia platform where players join rooms via 5-character codes, compete in real-time across multiple topics, and see live leaderboards & analytics. Demonstrates several MongoDB features: aggregation pipelines, text indexes, the `$sample` operator, and CRUD on player history.

---

## ✨ Features

- 🌐 **Real-time multiplayer** — multiple players, live synchronized questions, live scoreboard updates via WebSockets
- 🏠 **Room system** — create rooms with topic selection, share the code, friends join from anywhere
- ⚡ **Speed-based scoring** — faster correct answers earn more points (Kahoot-style)
- 📊 **Aggregation analytics** — average score per topic, accuracy %, games played, all via MongoDB aggregation pipelines
- 🏆 **Global leaderboard** — top players ranked by total score
- 🗂️ **Player history** — every game saved per user with full record
- 🎨 **Retro-arcade UI** — neon aesthetic, CSS grid background, scanlines, smooth animations

---

## 🛠️ Tech Stack

| Layer       | Tech                                |
|-------------|--------------------------------------|
| Backend     | FastAPI (async Python)               |
| Real-time   | WebSockets (FastAPI native)          |
| Database    | MongoDB + Motor (async driver)       |
| Frontend    | Vanilla JS + Chart.js                |
| Styling     | Hand-rolled CSS (Bungee + JetBrains Mono fonts) |

---

## 📦 MongoDB Schema

**`questions`** — quiz bank
```json
{ "topic": "Python", "question": "...", "options": ["A","B","C","D"], "answer": 0 }
```

**`games`** — completed game sessions
```json
{
  "room_code": "A7K2X", "topic": "Mixed", "host": "alex",
  "num_questions": 10, "ended_at": ISODate(...),
  "players": [{"name":"alex","score":7800,"correct":9,"rank":1}, ...]
}
```

**`players`** — user profiles + history (built via upsert + `$inc`)
```json
{ "name": "alex", "games_played": 5, "total_score": 32400,
  "total_correct": 41, "total_questions": 50, "history": [...] }
```

**Indexes created:** `topic`, text index on `question`, `room_code`, `ended_at`, unique on player `name`.

---

## 🚀 Setup (5 minutes)

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Set up MongoDB

**Option A — Local MongoDB**
```bash
# Make sure mongod is running on localhost:27017
cp .env.example .env
# Edit .env if needed
```

**Option B — MongoDB Atlas (free cloud, recommended)**
1. Create free cluster at https://www.mongodb.com/cloud/atlas
2. Get your connection string
3. Copy `.env.example` to `.env` and paste your URI:
```
MONGO_URI=mongodb+srv://<user>:<pass>@cluster.xxx.mongodb.net/?retryWrites=true&w=majority
```

### 3. Seed the question bank

```bash
python seed_questions.py
```
You should see: `[SEED] Inserted 50 questions`

### 4. Run the server

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 5. Play!

Open **http://localhost:8000** in two or more browser tabs (or share the URL on your local network).

- Tab 1: Enter a name, pick a topic, click **CREATE ROOM** → note the 5-char code
- Tab 2: Enter a different name, paste the code, click **JOIN GAME**
- Tab 1 (host): click **START GAME**
- Race to answer 10 questions!
- Visit **LEADERS** and **STATS** tabs to see aggregations populate.

### 6. Play with Friends Online (Cloudflare Tunnel)

If you want to play with friends who are not on your local network, the easiest and most secure way is to use a free Cloudflare Tunnel.

1. **Install Cloudflared**:
   - **Windows**: Run `winget install --id Cloudflare.cloudflared` in your terminal, or download it from [Cloudflare's website](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).
   - **macOS**: Run `brew install cloudflared`

2. **Start the Tunnel**:
   With your FastAPI server already running on port 8000, open a new terminal window and run:
   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```

3. **Share the Link**:
   Cloudflared will generate a random public URL (e.g., `https://random-words.trycloudflare.com`). Send this link to your friends, and they can join your quiz arena instantly from anywhere!

---

## 🧠 Key highlights

1. **Aggregation pipelines** -> `database.py` has 3 non-trivial pipelines:
   - `$sample` for random questions
   - `$project + $cond + $divide` for accuracy calc on the leaderboard
   - `$unwind + $group + $avg` for topic analytics
2. **Real-time architecture** -> WebSocket broadcast, room-based pub-sub
3. **Async I/O end-to-end** -> FastAPI + Motor, no blocking calls
4. **Indexes** -> created at startup, including a text index for future search
5. **Upsert pattern** -> player history grows incrementally with `$inc` and `$push`

---

## 📁 Project Structure

```
quiz-game/
├── main.py              # FastAPI app, WebSocket game loop
├── database.py          # MongoDB layer (Motor + aggregations)
├── seed_questions.py    # Seed 50 questions
├── requirements.txt
├── .env.example
└── static/
    ├── index.html       # Single-page UI
    ├── style.css        # Retro-arcade neon styling
    └── app.js           # Client WebSocket + UI logic
```

---

## 🎯 Demo flow

1. Open the app -> classic retro UI
2. Open 3 tabs or share the cloudflare link with friends -> all join a room -> show real-time lobby updates
3. Play a 10-question round -> show synchronized timer, live scoreboard
4. See **LEADERS** tab -> view the aggregation pipeline
5. See **STATS** tab -> view the Chart.js graph backed by `$group`