"""Хранение картинок: всё приводится к JPEG, который принимает Telegram."""
import io
import os
import re
import secrets
import time

from PIL import Image, ImageOps

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads')
URL_PATTERN = re.compile(r'/static/uploads/[0-9a-f]{32}\.jpg')


def save(data):
    """Сохраняет картинку из байтов и возвращает её адрес на сайте."""
    try:
        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
        image.load()
    except Exception:
        raise ValueError('Файл не является картинкой')

    if image.mode != 'RGB':
        # прозрачность заменяем белым фоном
        rgba = image.convert('RGBA')
        image = Image.new('RGB', rgba.size, 'white')
        image.paste(rgba, mask=rgba.getchannel('A'))
    image.thumbnail((2560, 2560))

    if max(image.size) > 20 * min(image.size):
        raise ValueError('Слишком вытянутая картинка: Telegram принимает не больше 20:1')

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = secrets.token_hex(16) + '.jpg'
    image.save(os.path.join(UPLOAD_DIR, name), 'JPEG', quality=92)
    return '/static/uploads/' + name


def path(url):
    if not URL_PATTERN.fullmatch(url):
        raise ValueError('Недопустимый адрес фото')
    return os.path.join(UPLOAD_DIR, url.rsplit('/', 1)[1])


def exists(url):
    return isinstance(url, str) and bool(URL_PATTERN.fullmatch(url)) and os.path.isfile(path(url))


def cleanup(used_urls, max_age=24 * 3600):
    """Удаляет старые картинки, на которые не ссылается ни один пост или канал."""
    if not os.path.isdir(UPLOAD_DIR):
        return
    for name in os.listdir(UPLOAD_DIR):
        file = os.path.join(UPLOAD_DIR, name)
        if '/static/uploads/' + name not in used_urls and time.time() - os.path.getmtime(file) > max_age:
            os.remove(file)
