"""
Seed quiz questions from OpenTDB (opentdb.com) into MongoDB.

Uses a session token stored in MongoDB so questions never repeat
across runs — the token tracks what's been served and skips dupes.
When all questions in a category are exhausted, the token auto-resets.

Run:  python seed_questions.py
Run again anytime to top up with fresh questions.
"""
import asyncio
import html
import random
import time

import requests

from database import db, questions_col, init_indexes

meta_col = db["meta"]

TOPICS = {
    "General Knowledge": 9,
    "Science":           17,   
    "History":           23,
    "Movies":            11,   
    "Sports":            21,
    "Music":             12,   
    "Computers":         18,   
    "Mathematics":       19,
}

QUESTIONS_PER_TOPIC = 20   
MAX_RETRIES = 3
RATE_LIMIT_SLEEP = 5       



async def get_or_create_token() -> str:
    """
    Retrieve a saved OpenTDB session token from MongoDB,
    or request a new one if none exists.
    The token tells OpenTDB which questions this client has
    already seen — guaranteeing no repeats until exhausted.

    NOTE: OpenTDB tokens expire after 6 hours of inactivity.
    """
    doc = await meta_col.find_one({"_id": "opentdb_token"})
    if doc:
        # validate the saved token is still alive
        token = doc["token"]
        check = requests.get(
            f"https://opentdb.com/api.php?amount=1&token={token}",
            timeout=10,
        )
        if check.status_code == 200 and check.json().get("response_code") in (0, 4):
            # 0 = ok, 4 = exhausted (still valid, just empty for this category)
            print(f"[TOKEN] Reusing saved session token: {token[:12]}...")
            return token
        print(f"[TOKEN] Saved token is stale — discarding and requesting new one...")
        await meta_col.delete_one({"_id": "opentdb_token"})

    print("[TOKEN] Requesting new OpenTDB session token...")
    r = requests.get("https://opentdb.com/api_token.php?command=request", timeout=10)
    r.raise_for_status()
    token = r.json()["token"]
    await meta_col.update_one(
        {"_id": "opentdb_token"},
        {"$set": {"token": token}},
        upsert=True,
    )
    print(f"[TOKEN] Token saved to MongoDB: {token[:12]}...")
    return token


async def reset_token(token: str) -> str:
    """Reset the token when all questions are exhausted for a category."""
    print("[TOKEN] Resetting exhausted token...")
    r = requests.get(
        f"https://opentdb.com/api_token.php?command=reset&token={token}",
        timeout=10,
    )
    r.raise_for_status()
    new_token = r.json()["token"]
    await meta_col.update_one(
        {"_id": "opentdb_token"},
        {"$set": {"token": new_token}},
    )
    return new_token



def parse_question(raw: dict, topic: str) -> dict:
    """
    Convert OpenTDB format → our MongoDB schema.

    OpenTDB gives:  correct_answer + incorrect_answers (3 items)
    We need:        options list (shuffled) + answer index

    Also decodes HTML entities e.g. &amp; &#039; &quot;
    """
    correct = html.unescape(raw["correct_answer"])
    wrong   = [html.unescape(a) for a in raw["incorrect_answers"]]

    options = wrong + [correct]   
    random.shuffle(options)       

    return {
        "topic":      topic,
        "question":   html.unescape(raw["question"]),
        "options":    options,
        "answer":     options.index(correct),   
        "difficulty": raw.get("difficulty", "medium"),
        "source":     "opentdb",
    }


async def fetch_topic(topic: str, category_id: int, token: str, amount: int = 20) -> list[dict]:
    """Fetch `amount` multiple-choice questions for one topic."""
    url = (
        f"https://opentdb.com/api.php"
        f"?amount={amount}&category={category_id}&type=multiple&token={token}"
    )

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"  [{topic}] Fetching {amount} questions (attempt {attempt})...")
        try:
            r = requests.get(url, timeout=10)

            if r.status_code == 429:
                wait = RATE_LIMIT_SLEEP * attempt   # back off harder each retry
                print(f"  [{topic}] HTTP 429 — sleeping {wait}s before retry...")
                time.sleep(wait)
                continue

            r.raise_for_status()

        except requests.exceptions.HTTPError as e:
            print(f"  [{topic}] HTTP error: {e} — skipping")
            return []

        data = r.json()
        code = data["response_code"]

        if code == 0:
            questions = [parse_question(q, topic) for q in data["results"]]
            print(f"  [{topic}] [OK] Got {len(questions)} questions")
            return questions

        elif code == 3:
            print(f"  [{topic}] Token expired (code 3) — requesting new token...")
            await meta_col.delete_one({"_id": "opentdb_token"})
            token = await get_or_create_token()
            url = (
                f"https://opentdb.com/api.php"
                f"?amount={amount}&category={category_id}&type=multiple&token={token}"
            )

        elif code == 4:
            print(f"  [{topic}] Token exhausted — resetting...")
            token = await reset_token(token)
            url = (
                f"https://opentdb.com/api.php"
                f"?amount={amount}&category={category_id}&type=multiple&token={token}"
            )

        elif code == 5:
            wait = RATE_LIMIT_SLEEP * attempt
            print(f"  [{topic}] Rate limited (code 5) — sleeping {wait}s...")
            time.sleep(wait)

        else:
            print(f"  [{topic}] OpenTDB error code {code} — skipping")
            return []

    return []



async def main():
    print("=" * 52)
    print("  QUIZ ARENA — OpenTDB question seeder")
    print("=" * 52)

    token = await get_or_create_token()

    all_questions = []
    for topic, cat_id in TOPICS.items():
        qs = await fetch_topic(topic, cat_id, token, amount=QUESTIONS_PER_TOPIC)
        all_questions.extend(qs)
        time.sleep(6)   
    if not all_questions:
        print("[ERROR] No questions fetched. Check your internet connection.")
        return

    inserted = 0
    for q in all_questions:
        result = await questions_col.update_one(
            {"topic": q["topic"], "question": q["question"]},
            {"$setOnInsert": q},
            upsert=True,
        )
        if result.upserted_id:
            inserted += 1

    skipped = len(all_questions) - inserted
    total   = await questions_col.count_documents({})

    await init_indexes()

    print()
    print(f"[DONE] Inserted: {inserted} new  |  Skipped (already exist): {skipped}")
    print(f"[DB]   Total questions in MongoDB: {total}")
    print()
    print("Run again anytime to top up with fresh questions.")
    print("Session token saved — OpenTDB won't repeat questions.")
    print()
    print("Start the server:  uvicorn main:app --reload")


if __name__ == "__main__":
    asyncio.run(main())