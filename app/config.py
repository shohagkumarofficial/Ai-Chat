import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATA_DIR = os.getenv("DATA_DIR", "data")
DB_PATH = os.getenv("DB_PATH", os.path.join(DATA_DIR, "bot.db"))
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "20"))
ALLOW_HTTP = os.getenv("ALLOW_HTTP", "0") == "1"
SYSTEM_PROMPT = os.getenv(
    "SYSTEM_PROMPT",
    "You are a helpful assistant. Reply in the same language the user writes in.",
)
# খালি থাকলে সবাই ব্যবহার করতে পারবে। চাইলে কমা দিয়ে ইউজার আইডি দিন: 123,456
ALLOWED_USER_IDS = {
    int(x)
    for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",")
    if x.strip().isdigit()
}
