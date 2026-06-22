import os
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "quiz_arena")

client = AsyncIOMotorClient(MONGO_URI)
db = client[DB_NAME]


questions_col = db["questions"]
games_col = db["games"]
players_col = db["players"]


async def init_indexes():
    """Create indexes for performance + text search."""
    await questions_col.create_index("topic")
    await questions_col.create_index([("question", "text")])
    await games_col.create_index("room_code")
    await games_col.create_index("ended_at")
    await players_col.create_index("name", unique=True)
    print("[DB] Indexes initialized")


async def get_topics():
    """Distinct topic list — used by the lobby UI."""
    return await questions_col.distinct("topic")


async def get_random_questions(topic: str, n: int = 10):
    """Aggregation: $match by topic then $sample to randomize."""
    pipeline = [
        {"$match": {"topic": topic}} if topic != "Mixed" else {"$match": {}},
        {"$sample": {"size": n}},
    ]
    return await questions_col.aggregate(pipeline).to_list(length=n)


async def save_game(game_doc: dict):
    """Persist a finished game session."""
    await games_col.insert_one(game_doc)
    # Update player stats
    for p in game_doc["players"]:
        await players_col.update_one(
            {"name": p["name"]},
            {
                "$inc": {
                    "games_played": 1,
                    "total_score": p["score"],
                    "total_correct": p["correct"],
                    "total_questions": game_doc["num_questions"],
                },
                "$push": {
                    "history": {
                        "room": game_doc["room_code"],
                        "topic": game_doc["topic"],
                        "score": p["score"],
                        "rank": p["rank"],
                        "played_at": game_doc["ended_at"],
                    }
                },
            },
            upsert=True,
        )


async def get_global_leaderboard(limit: int = 10):
    """Aggregation pipeline showing top players overall."""
    pipeline = [
        {
            "$project": {
                "_id": 0,
                "name": 1,
                "games_played": 1,
                "total_score": 1,
                "accuracy": {
                    "$cond": [
                        {"$gt": ["$total_questions", 0]},
                        {"$multiply": [{"$divide": ["$total_correct", "$total_questions"]}, 100]},
                        0,
                    ]
                },
            }
        },
        {"$sort": {"total_score": -1}},
        {"$limit": limit},
    ]
    return await players_col.aggregate(pipeline).to_list(length=limit)


async def get_topic_analytics():
    """Aggregation: average score per topic across all games."""
    pipeline = [
        {"$unwind": "$players"},
        {
            "$group": {
                "_id": "$topic",
                "avg_score": {"$avg": "$players.score"},
                "avg_accuracy": {
                    "$avg": {
                        "$multiply": [
                            {"$divide": ["$players.correct", "$num_questions"]},
                            100,
                        ]
                    }
                },
                "games": {"$sum": 1},
            }
        },
        {"$sort": {"games": -1}},
        {
            "$project": {
                "_id": 0,
                "topic": "$_id",
                "avg_score": 1,
                "avg_accuracy": 1,
                "games": 1,
            }
        },
    ]
    return await games_col.aggregate(pipeline).to_list(length=50)


async def get_player_history(name: str):
    """Get a single player's game history."""
    doc = await players_col.find_one({"name": name})
    if not doc:
        return None
    doc.pop("_id", None)
    return doc