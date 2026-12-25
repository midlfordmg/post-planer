import sqlite3
from contextlib import contextmanager

DB_PATH = 'database.db'


@contextmanager
def connect():
    """Соединение, которое само делает commit (или rollback) и закрывается."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            display_name TEXT NOT NULL,
            avatar TEXT DEFAULT "/static/avatars/default.png",
            bot_api TEXT,
            timezone TEXT DEFAULT "Europe/Moscow"
            )
        ''')
        # Колонки, появившиеся позже: добавляются и в уже существующую базу
        user_columns = [row['name'] for row in conn.execute('PRAGMA table_info(users)')]
        for column in ('danbooru_login', 'danbooru_api_key'):
            if column not in user_columns:
                conn.execute(f'ALTER TABLE users ADD COLUMN {column} TEXT')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            channel_link TEXT,
            channel_name TEXT,
            channel_avatar TEXT
            )
        ''')
        # Старая таблица posts (без года) переименовывается, данные из неё не удаляются
        columns = [row['name'] for row in conn.execute('PRAGMA table_info(posts)')]
        if columns and 'year' not in columns:
            conn.execute('ALTER TABLE posts RENAME TO posts_old')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            destination_id INTEGER NOT NULL,          -- channels.id
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            day INTEGER NOT NULL,
            hour INTEGER NOT NULL,
            unix_time INTEGER NOT NULL,
            text TEXT NOT NULL DEFAULT "",
            photos TEXT NOT NULL DEFAULT "[]",        -- JSON-список адресов фото
            status TEXT NOT NULL DEFAULT "scheduled", -- scheduled / sending / failed
            error TEXT,
            UNIQUE (destination_id, year, month, day, hour)
            )
        ''')
        remove_duplicate_channels(conn)


def remove_duplicate_channels(conn):
    """Убирает повторы канала, переносит их посты в тот, что был добавлен первым."""
    duplicates = conn.execute('''
    SELECT c.id, first.id AS first_id
    FROM channels c
    JOIN (SELECT MIN(id) AS id, owner_id, channel_id FROM channels GROUP BY owner_id, channel_id) first
      ON first.owner_id = c.owner_id AND first.channel_id = c.channel_id
    WHERE c.id != first.id''').fetchall()
    for row in duplicates:
        conn.execute('UPDATE OR IGNORE posts SET destination_id = ? WHERE destination_id = ?',
                     (row['first_id'], row['id']))
        # если на тот же час есть посты в обоих, дубль остаётся, чтобы ничего не потерять
        conn.execute('''DELETE FROM channels WHERE id = ?
                        AND NOT EXISTS (SELECT 1 FROM posts WHERE destination_id = ?)''', (row['id'], row['id']))
