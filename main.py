from flask import request, Flask, jsonify, session, render_template, redirect
from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo
import json
import os
import re
import secrets
import sqlite3
import time
import bcrypt

import images
import parsers
import scheduler
import telegram_api
from db import connect, init_db


def load_secret_key():
    """Берёт ключ из переменной SECRET_KEY, иначе создаёт свой и хранит в secret.key."""
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    if not os.path.exists('secret.key'):
        with open('secret.key', 'w') as file:
            file.write(secrets.token_hex(32))
    with open('secret.key') as file:
        return file.read().strip()


app = Flask(__name__)
app.secret_key = load_secret_key()
app.config.update(
    SESSION_COOKIE_SAMESITE='Lax',  # чужие сайты не смогут отправлять запросы от имени пользователя
    MAX_CONTENT_LENGTH=25 * 1024 * 1024,
    SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE') == '1',  # на сервере с HTTPS
)
init_db()


def error(message, code=400):
    return jsonify({"status": "error", "message": message}), code


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            return error("Войдите в аккаунт", 401)
        return view(*args, **kwargs)
    return wrapper


def get_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    with connect() as conn:
        user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        session.clear()
    return user


@app.context_processor
def myself_data():
    user = get_user()
    if not user:
        return {}
    return {"myself": {key: user[key] for key in ('username', 'display_name', 'avatar')}}


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


#authorization block
@app.route('/register', methods=['POST'])
def register():
    if os.environ.get('ALLOW_REGISTRATION') == '0':
        return error("Регистрация закрыта", 403)
    data = json_body()
    username = data.get('username')
    password = data.get('password')
    display_name = data.get('display_name')

    if not username or not password or not display_name:
        return error("Заполните все поля")
    if len(password.encode()) > 72:
        return error("Пароль слишком длинный")

    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt())

    try:
        with connect() as conn:
            user_id = conn.execute('INSERT INTO users (username, password, display_name) VALUES (?, ?, ?)',
                                   (username, hashed, display_name)).lastrowid
        return jsonify({"status": "success register", "id": user_id}), 200
    except sqlite3.IntegrityError:
        return error("Пользователь с таким логином уже есть")


@app.route('/login', methods=['POST'])
def login():
    data = json_body()
    username = data.get('username')
    password = data.get('password')
    if not username or not password:
        return error("Введите логин и пароль")

    with connect() as conn:
        row = conn.execute('SELECT id, password FROM users WHERE username = ?', (username,)).fetchone()

    # одна и та же ошибка, чтобы нельзя было перебором узнать существующие логины
    if not row or len(password.encode()) > 72 or not bcrypt.checkpw(password.encode(), row['password']):
        return error("Неверный логин или пароль", 401)
    session['user_id'] = row['id']
    return jsonify({"status": "success login"}), 200


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"status": "success"}), 200


#render templates block
@app.route('/')
def index():
    if not get_user():
        return redirect('/login_page')
    return render_template("index.html")


@app.route('/login_page')
def login_page():
    if get_user():
        return redirect('/')
    return render_template("login.html")


@app.route('/register_page')
def register_page():
    if get_user():
        return redirect('/')
    return render_template("register.html")


#settings block
@app.route('/get_settings', methods=['GET'])
@login_required
def get_settings():
    user = get_user()
    return jsonify({key: user[key] for key in ('display_name', 'bot_api', 'timezone', 'danbooru_login', 'danbooru_api_key')})


def to_unix(year, month, day, hour, timezone):
    return int(datetime(year, month, day, hour, tzinfo=ZoneInfo(timezone)).timestamp())


@app.route('/save_settings', methods=['POST'])
@login_required
def save_settings():
    data = json_body()
    user_id = session['user_id']
    bot_api = (data.get('botAPI') or '').strip()
    display_name = data.get('displayName')
    timezone = data.get('timezone')
    danbooru_login = str(data.get('danbooruLogin') or '').strip()
    danbooru_key = str(data.get('danbooruKey') or '').strip()
    if bool(danbooru_login) != bool(danbooru_key):
        return error("Для Danbooru заполните и логин, и API-ключ, либо оставьте оба поля пустыми")
    if not display_name or not timezone:
        return error("Укажите имя и часовой пояс")
    if bot_api and not re.fullmatch(r'\d+:[\w-]+', bot_api):
        return error("Токен бота выглядит как 123456:ABC...")
    try:
        ZoneInfo(timezone)
    except Exception:
        return error("Неизвестный часовой пояс")

    with connect() as conn:
        # Один токен нельзя сохранить на двух аккаунтах; проверка и запись одной командой
        saved = conn.execute('''
            UPDATE users SET display_name = ?, bot_api = ?, timezone = ?
            WHERE id = ? AND (? = '' OR NOT EXISTS (SELECT 1 FROM users WHERE bot_api = ? AND id != ?))''',
            (display_name, bot_api, timezone, user_id, bot_api, bot_api, user_id)).rowcount
        if not saved:
            return error("Этот токен бота уже используется в другом аккаунте", 409)
        conn.execute('UPDATE users SET danbooru_login = ?, danbooru_api_key = ? WHERE id = ?',
                     (danbooru_login, danbooru_key, user_id))
        # Посты остаются на тех же часах, но уже по новому поясу
        posts = conn.execute('''
            SELECT p.id, p.year, p.month, p.day, p.hour FROM posts p
            JOIN channels c ON c.id = p.destination_id
            WHERE c.owner_id = ? AND p.status = 'scheduled' ''', (user_id,)).fetchall()
        for p in posts:
            conn.execute('UPDATE posts SET unix_time = ? WHERE id = ?',
                         (to_unix(p['year'], p['month'], p['day'], p['hour'], timezone), p['id']))
    return jsonify({"status": "success", "message": "Настройки сохранены"}), 200


#channels block
def channel_json(row):
    return {"id": row['id'], "name": row['channel_name'], "link": row['channel_link'],
            "avatar": row['channel_avatar']}


def own_channel(channel_id):
    with connect() as conn:
        return conn.execute('SELECT * FROM channels WHERE id = ? AND owner_id = ?',
                            (channel_id, session['user_id'])).fetchone()


@app.route('/api/channels', methods=['GET'])
@login_required
def get_channels():
    with connect() as conn:
        rows = conn.execute('SELECT * FROM channels WHERE owner_id = ? ORDER BY id', (session['user_id'],)).fetchall()
    return jsonify([channel_json(row) for row in rows])


@app.route('/api/channels', methods=['POST'])
@login_required
def add_channel():
    data = json_body()
    link = str(data.get('link') or '').strip()
    chat_id = str(data.get('channel_id') or '').strip()
    if not link or not re.fullmatch(r'-?\d{5,20}', chat_id):
        return error("Укажите ссылку и числовой ID канала")
    token = get_user()['bot_api']
    if not token:
        return error("Сначала укажите токен бота в настройках")
    with connect() as conn:
        if conn.execute('SELECT 1 FROM channels WHERE owner_id = ? AND channel_id = ?',
                        (session['user_id'], int(chat_id))).fetchone():
            return error("Этот канал уже добавлен")
    try:
        name, avatar = telegram_api.channel_info(token, int(chat_id))
    except telegram_api.TelegramError as e:
        return error(str(e))
    # Пока шёл запрос к Telegram, канал мог добавиться другим запросом,
    # поэтому проверка и вставка выполняются одной командой
    with connect() as conn:
        cursor = conn.execute('''
            INSERT INTO channels (owner_id, channel_id, channel_link, channel_name, channel_avatar)
            SELECT ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM channels WHERE owner_id = ? AND channel_id = ?)''',
            (session['user_id'], int(chat_id), link, name, avatar, session['user_id'], int(chat_id)))
        if not cursor.rowcount:
            return error("Этот канал уже добавлен")
        new_id = cursor.lastrowid
    return jsonify(channel_json(own_channel(new_id)))


#posts block
def post_json(row):
    return {"id": row['id'], "year": row['year'], "month": row['month'], "day": row['day'],
            "hour": row['hour'], "text": row['text'], "photos": json.loads(row['photos']),
            "error": row['error']}


@app.route('/api/channels/<int:channel_id>/posts', methods=['GET'])
@login_required
def get_posts(channel_id):
    if not own_channel(channel_id):
        return error("Канал не найден", 404)
    with connect() as conn:
        rows = conn.execute('SELECT * FROM posts WHERE destination_id = ? AND year = ? AND month = ?',
                            (channel_id, request.args.get('year', type=int),
                             request.args.get('month', type=int))).fetchall()
    return jsonify([post_json(row) for row in rows])


def store_post(channel_id, post_id=None):
    """Проверяет данные из редактора и создаёт или обновляет пост."""
    data = json_body()
    text = data.get('text', '')
    photos = data.get('photos', [])
    try:
        date = [int(data[key]) for key in ('year', 'month', 'day', 'hour')]
        unix_time = to_unix(*date, get_user()['timezone'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return error("Неверная дата")
    if unix_time <= time.time():
        return error("Невозможно выбрать прошедший час")
    if not isinstance(text, str) or not isinstance(photos, list) or len(photos) > 10:
        return error("Неверные данные поста")
    if not all(images.exists(url) for url in photos):
        return error("Картинка не найдена, загрузите её заново")
    if not text.strip() and not photos:
        return error("Пост пустой")
    # Telegram считает длину в единицах UTF-16 (эмодзи занимают две)
    if len(text.encode('utf-16-le')) // 2 > (1024 if photos else 4096):
        return error("Описание слишком длинное для Telegram")

    values = (*date, unix_time, text, json.dumps(photos))
    try:
        with connect() as conn:
            if post_id is None:
                post_id = conn.execute('''
                    INSERT INTO posts (destination_id, year, month, day, hour, unix_time, text, photos)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', (channel_id, *values)).lastrowid
            else:
                updated = conn.execute('''
                    UPDATE posts SET year = ?, month = ?, day = ?, hour = ?, unix_time = ?, text = ?, photos = ?,
                                     status = 'scheduled', error = NULL
                    WHERE id = ? AND status != 'sending' ''', (*values, post_id)).rowcount
                if not updated:
                    return error("Пост уже отправляется или отправлен", 409)
            row = conn.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    except sqlite3.IntegrityError:
        return error("На этот час уже есть пост", 409)
    return jsonify(post_json(row))


def own_post(post_id):
    with connect() as conn:
        return conn.execute('''
            SELECT p.* FROM posts p JOIN channels c ON c.id = p.destination_id
            WHERE p.id = ? AND c.owner_id = ?''', (post_id, session['user_id'])).fetchone()


@app.route('/api/channels/<int:channel_id>/posts', methods=['POST'])
@login_required
def create_post(channel_id):
    if not own_channel(channel_id):
        return error("Канал не найден", 404)
    return store_post(channel_id)


@app.route('/api/posts/<int:post_id>', methods=['PUT'])
@login_required
def update_post(post_id):
    post = own_post(post_id)
    if not post:
        return error("Пост не найден: возможно, он уже опубликован", 404)
    return store_post(post['destination_id'], post_id)


@app.route('/api/posts/<int:post_id>', methods=['DELETE'])
@login_required
def delete_post(post_id):
    if not own_post(post_id):
        return error("Пост не найден: возможно, он уже опубликован", 404)
    with connect() as conn:
        if not conn.execute("DELETE FROM posts WHERE id = ? AND status != 'sending'", (post_id,)).rowcount:
            return error("Пост уже отправляется", 409)
    return jsonify({})


#content block
@app.route('/api/parse', methods=['POST'])
@login_required
def parse_link():
    data = json_body()
    username = None
    channel = own_channel(data.get('channel'))
    if channel:
        match = re.search(r't\.me/([A-Za-z]\w{3,})/?$', channel['channel_link'] or '')
        username = match[1] if match else None
    try:
        user = get_user()
        auth = None
        if user['danbooru_login'] and user['danbooru_api_key']:
            auth = (user['danbooru_login'], user['danbooru_api_key'])
        return jsonify(parsers.parse(str(data.get('url') or ''), username, auth))
    except parsers.ParseError as e:
        return error(str(e))


@app.route('/api/upload', methods=['POST'])
@login_required
def upload():
    file = request.files.get('file')
    if not file:
        return error("Файл не выбран")
    try:
        return jsonify({"url": images.save(file.read())})
    except ValueError as e:
        return error(str(e))


@app.errorhandler(413)
def too_large(_):
    return error("Файл больше 25 МБ", 413)


if __name__ == '__main__':
    debug = os.environ.get('FLASK_DEBUG') == '1'
    scheduler.start()
    # Перезагрузчик отключён, иначе планировщик запустится дважды
    host = os.environ.get('HOST', '127.0.0.1')
    if debug:
        app.run(host=host, debug=True, use_reloader=False)
    else:
        from waitress import serve
        serve(app, host=host, port=5000)
