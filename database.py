import sqlite3
from datetime import datetime

DB = "telemate.db"

def get_conn():
    return sqlite3.connect(DB)

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        slack_user_id TEXT PRIMARY KEY,
        telegram_phone TEXT,
        prefs_json TEXT DEFAULT '{"quality":"720p","auto_leave":true}'
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS channels (
        channel_id TEXT PRIMARY KEY,
        name TEXT,
        join_date TEXT,
        last_read TEXT,
        is_promo INTEGER DEFAULT 0,
        auto_leave INTEGER DEFAULT 1,
        is_watched INTEGER DEFAULT 0,
        last_checked TEXT,
        watch_type TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slack_user_id TEXT,
        filename TEXT,
        source_bot TEXT,
        source_channel TEXT,
        size_mb REAL,
        download_date TEXT,
        tags TEXT,
        slack_file_url TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS spam_signatures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pattern TEXT UNIQUE,
        risk_score INTEGER,
        category TEXT,
        hits INTEGER DEFAULT 1
    )''')
    conn.commit()
    conn.close()
    print("✅ Database initialized")

def upsert_channel(channel_id, name, unread_count=0):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM channels WHERE channel_id=?", (channel_id,))
    if not c.fetchone():
        c.execute("INSERT INTO channels (channel_id, name, join_date) VALUES (?, ?, ?)", 
                  (channel_id, name, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_channels():
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM channels")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def set_channel_watched(channel_id, watch_type):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE channels SET is_watched=1, watch_type=? WHERE channel_id=?", (watch_type, channel_id))
    conn.commit()
    conn.close()

def get_watched_channels():
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM channels WHERE is_watched=1")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_channel_last_checked(channel_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE channels SET last_checked=? WHERE channel_id=?", (datetime.now().isoformat(), channel_id))
    conn.commit()
    conn.close()

def update_channel_status(channel_id, field, value):
    conn = get_conn()
    c = conn.cursor()
    c.execute(f"UPDATE channels SET {field}=? WHERE channel_id=?", (value, channel_id))
    conn.commit()
    conn.close()

def add_download(slack_user_id, filename, source, size_mb, tags, slack_file_url):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""INSERT INTO downloads 
                 (slack_user_id, filename, source_bot, size_mb, download_date, tags, slack_file_url) 
                 VALUES (?, ?, ?, ?, ?, ?, ?)""", 
              (slack_user_id, filename, source, size_mb, datetime.now().isoformat(), tags, slack_file_url))
    conn.commit()
    conn.close()

def search_downloads(query):
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    like_q = f"%{query}%"
    c.execute("SELECT * FROM downloads WHERE filename LIKE ? OR tags LIKE ? OR source_bot LIKE ?", (like_q, like_q, like_q))
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_spam_signatures():
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM spam_signatures")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_spam_signature(pattern, risk_score, category):
    conn = get_conn()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO spam_signatures (pattern, risk_score, category) VALUES (?, ?, ?)",
                  (pattern, risk_score, category))
    except sqlite3.IntegrityError:
        c.execute("UPDATE spam_signatures SET hits = hits + 1 WHERE pattern=?", (pattern,))
    conn.commit()
    conn.close()
