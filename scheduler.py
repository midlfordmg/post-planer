"""Фоновый поток: раз в 30 секунд публикует посты, время которых пришло."""
import json
import logging
import threading
import time

import images
import telegram_api
from db import connect

INTERVAL = 30


def publish_due():
    with connect() as conn:
        due = [row['id'] for row in conn.execute(
            "SELECT id FROM posts WHERE status = 'scheduled' AND unix_time <= ? ORDER BY unix_time",
            (int(time.time()),))]

    for post_id in due:
        with connect() as conn:
            # «Забираем» пост, чтобы его не отредактировали и не отправили дважды
            claimed = conn.execute(
                "UPDATE posts SET status = 'sending' WHERE id = ? AND status = 'scheduled' AND unix_time <= ?",
                (post_id, int(time.time()))).rowcount
            if not claimed:
                continue
            post = conn.execute('''
                SELECT p.text, p.photos, c.channel_id, u.bot_api
                FROM posts p
                JOIN channels c ON c.id = p.destination_id
                JOIN users u ON u.id = c.owner_id
                WHERE p.id = ?''', (post_id,)).fetchone()
        try:
            if not post or not post['bot_api']:
                raise telegram_api.TelegramError('Не указан токен бота в настройках')
            telegram_api.publish(post['bot_api'], post['channel_id'], post['text'], json.loads(post['photos']))
        except telegram_api.TelegramError as error:
            fail(post_id, str(error))
        except Exception as error:
            logging.error('Пост %s не отправлен: %s', post_id, type(error).__name__)
            fail(post_id, 'Внутренняя ошибка при отправке')
        else:
            # Удаляем только после успешной отправки
            with connect() as conn:
                conn.execute('DELETE FROM posts WHERE id = ?', (post_id,))
        time.sleep(1)  # не упираемся в лимиты Telegram


def fail(post_id, message):
    with connect() as conn:
        conn.execute("UPDATE posts SET status = 'failed', error = ? WHERE id = ?", (message, post_id))


def cleanup_images():
    with connect() as conn:
        used = {url for row in conn.execute('SELECT photos FROM posts') for url in json.loads(row['photos'])}
        used |= {row['channel_avatar'] for row in conn.execute('SELECT channel_avatar FROM channels')}
    images.cleanup(used)


def run():
    last_cleanup = 0
    while True:
        try:
            publish_due()
            if time.time() - last_cleanup > 3600:
                cleanup_images()
                last_cleanup = time.time()
        except Exception:
            logging.exception('Ошибка планировщика')
        time.sleep(INTERVAL)


def start():
    # Если сервер остановили во время отправки, неизвестно, ушёл ли пост
    with connect() as conn:
        conn.execute("""UPDATE posts SET status = 'failed',
                        error = 'Сервер перезапустился во время отправки. Проверьте канал'
                        WHERE status = 'sending'""")
    threading.Thread(target=run, daemon=True).start()
