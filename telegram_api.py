"""Небольшая обёртка над Telegram Bot API.

Токен бота входит в адрес запроса, поэтому тексты сетевых исключений
наружу не передаются и не логируются.
"""
import json

import requests

import images


class TelegramError(Exception):
    pass


def call(token, method, data=None, files=None):
    try:
        response = requests.post(f'https://api.telegram.org/bot{token}/{method}',
                                 data=data, files=files, timeout=60)
        result = response.json()
    except (requests.RequestException, ValueError):
        raise TelegramError('Нет ответа от Telegram. Проверьте канал: сообщение могло уйти') from None
    if not result.get('ok'):
        raise TelegramError('Telegram: ' + result.get('description', 'неизвестная ошибка'))
    return result['result']


def channel_info(token, chat_id):
    """Название и аватарка канала. Заодно проверяет, что бот может в нём постить."""
    chat = call(token, 'getChat', {'chat_id': chat_id})
    if chat.get('type') != 'channel':
        raise TelegramError('Это не канал')
    me = call(token, 'getMe')
    member = call(token, 'getChatMember', {'chat_id': chat_id, 'user_id': me['id']})
    if member.get('status') != 'administrator' or not member.get('can_post_messages'):
        raise TelegramError('Сделайте бота администратором канала с правом публикации')

    avatar = None
    if chat.get('photo'):
        try:
            file = call(token, 'getFile', {'file_id': chat['photo']['big_file_id']})
            response = requests.get(f'https://api.telegram.org/file/bot{token}/{file["file_path"]}', timeout=30)
            response.raise_for_status()
            avatar = images.save(response.content)
        except (TelegramError, requests.RequestException, ValueError):
            pass  # канал добавится и без аватарки
    return chat.get('title') or 'Канал', avatar


def publish(token, chat_id, text, photos):
    if not photos:
        call(token, 'sendMessage', {'chat_id': chat_id, 'text': text})
        return
    files = {}
    try:
        for i, url in enumerate(photos):
            files[f'photo{i}'] = open(images.path(url), 'rb')
        if len(photos) == 1:
            call(token, 'sendPhoto', {'chat_id': chat_id, 'caption': text}, {'photo': files['photo0']})
        else:
            media = [{'type': 'photo', 'media': f'attach://photo{i}'} for i in range(len(photos))]
            media[0]['caption'] = text  # подпись первой картинки становится подписью альбома
            call(token, 'sendMediaGroup', {'chat_id': chat_id, 'media': json.dumps(media)}, files)
    except OSError:
        raise TelegramError('Не найден файл картинки') from None
    finally:
        for file in files.values():
            file.close()
