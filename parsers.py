"""Превращает ссылку на Danbooru / Pixiv / X в текст и картинки поста.

Danbooru: официальный JSON API.
Pixiv и X: неофициальные адреса, которыми пользуются сами сайты.
Они могут измениться без предупреждения.
"""
import html
import re
from urllib.parse import urlparse

import requests

import images

MAX_PHOTOS = 10
MAX_DOWNLOAD = 25 * 1024 * 1024
USER_AGENT = 'Alums/1.0 (Telegram post scheduler)'
# Картинки скачиваются только с этих адресов
IMAGE_HOSTS = {'cdn.donmai.us', 'danbooru.donmai.us', 'i.pximg.net', 'pbs.twimg.com'}
FORBIDDEN_TAGS = {'loli', 'shota'}


class ParseError(Exception):
    pass


def fetch_json(url, **kwargs):
    kwargs.setdefault('headers', {}).setdefault('User-Agent', USER_AGENT)
    try:
        response = requests.get(url, timeout=20, **kwargs)
        if response.status_code == 401:
            raise ParseError('Неверный логин или API-ключ Danbooru, проверьте настройки')
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError):
        raise ParseError('Сайт не отдал данные о посте. Проверьте ссылку или попробуйте позже') from None


def download(url, referer=None):
    parsed = urlparse(url or '')
    if parsed.scheme != 'https' or parsed.hostname not in IMAGE_HOSTS:
        raise ParseError('Неожиданный адрес картинки')
    headers = {'User-Agent': USER_AGENT}
    if referer:
        headers['Referer'] = referer
    try:
        with requests.get(url, headers=headers, timeout=30, stream=True, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ParseError('Не удалось скачать картинку')
            data = bytearray()
            for chunk in response.iter_content(65536):
                data += chunk
                if len(data) > MAX_DOWNLOAD:
                    raise ParseError('Картинка слишком большая')
        return images.save(bytes(data))
    except requests.RequestException:
        raise ParseError('Не удалось скачать картинку') from None
    except ValueError as error:
        raise ParseError(str(error)) from None


def hashtag(tag, channel_username):
    name = re.sub(r'(_\([^)]*\))+$', '', tag)            # kal'tsit_(arknights) -> kal'tsit
    name = '_'.join(part[:1].upper() + part[1:] for part in name.split('_'))
    name = re.sub(r'\W', '', name).strip('_')
    if not name:
        return ''
    # #Тег@канал ищет только внутри своего канала
    return f'#{name}@{channel_username}' if channel_username else f'#{name}'


def result(artist, site, link, photos, characters=(), franchises=()):
    """Части подписи отдаются и по отдельности: редактору они нужны, чтобы не плодить повторы."""
    return {'characters': list(dict.fromkeys(filter(None, characters))),
            'franchises': list(dict.fromkeys(filter(None, franchises))),
            'credit': f'by {artist} | from {site}' if artist else f'from {site}',
            'link': link,
            'photos': photos}


def parse_danbooru(url, channel_username, auth):
    match = re.search(r'/posts/(\d+)', url.path)
    if not match:
        raise ParseError('Нужна ссылка вида danbooru.donmai.us/posts/123')
    post = fetch_json(f'https://danbooru.donmai.us/posts/{match[1]}.json', auth=auth)

    if FORBIDDEN_TAGS & set(post.get('tag_string', '').split()):
        raise ParseError('Этот пост нельзя использовать: запрещённые теги')
    image_url = post.get('file_url')
    if post.get('file_ext') not in ('jpg', 'jpeg', 'png', 'webp') or post.get('file_size', 0) > 10_000_000:
        image_url = post.get('large_file_url')
    if not image_url:
        raise ParseError('Danbooru не отдаёт картинку этого поста (возможно, нужен аккаунт)')

    characters = [hashtag(t, channel_username) for t in post.get('tag_string_character', '').split()]
    franchises = [hashtag(t, None) for t in post.get('tag_string_copyright', '').split()[:3]]
    artist = ', '.join(post.get('tag_string_artist', '').split())

    source = post.get('source') or ''
    host = urlparse(source).hostname or ''
    site, link = 'Danbooru', f'https://danbooru.donmai.us/posts/{match[1]}'
    if post.get('pixiv_id'):
        site, link = 'Pixiv', f'https://www.pixiv.net/en/artworks/{post["pixiv_id"]}'
    elif host.removeprefix('www.') in ('x.com', 'twitter.com'):
        site, link = 'X', source

    return result(artist, site, link, [download(image_url)], characters, franchises)


def parse_pixiv(url, channel_username, auth):
    match = re.search(r'/artworks/(\d+)', url.path)
    if not match:
        raise ParseError('Нужна ссылка вида pixiv.net/artworks/123')
    referer = 'https://www.pixiv.net/'
    headers = {'Referer': referer}
    info = fetch_json(f'https://www.pixiv.net/ajax/illust/{match[1]}', headers=dict(headers)).get('body') or {}
    tags = {t.get('tag', '').lower() for t in (info.get('tags') or {}).get('tags', [])}
    if tags & (FORBIDDEN_TAGS | {'ロリ', 'ショタ'}):
        raise ParseError('Этот пост нельзя использовать: запрещённые теги')
    pages = fetch_json(f'https://www.pixiv.net/ajax/illust/{match[1]}/pages', headers=dict(headers)).get('body') or []
    urls = [(page.get('urls') or {}).get('regular') for page in pages[:MAX_PHOTOS]]
    if not urls or not all(urls):
        raise ParseError('Pixiv не отдаёт картинки без входа в аккаунт')
    return result(info.get('userName'), 'Pixiv', f'https://www.pixiv.net/en/artworks/{match[1]}',
                  [download(u, referer) for u in urls])


def parse_x(url, channel_username, auth):
    match = re.search(r'/status/(\d+)', url.path)
    if not match:
        raise ParseError('Нужна ссылка вида x.com/имя/status/123')
    tweet = fetch_json('https://cdn.syndication.twimg.com/tweet-result',
                       params={'id': match[1], 'token': 'a', 'lang': 'en'})
    urls = [m['media_url_https'] for m in tweet.get('mediaDetails', []) if m.get('type') == 'photo']
    if not urls:
        raise ParseError('X не отдал картинки этого поста')
    author = html.unescape((tweet.get('user') or {}).get('screen_name', ''))
    link = f'https://x.com/{author or "i"}/status/{match[1]}'
    return result(author, 'X', link, [download(u + '?name=orig') for u in urls[:MAX_PHOTOS]])


SITES = {'danbooru.donmai.us': parse_danbooru, 'pixiv.net': parse_pixiv,
         'x.com': parse_x, 'twitter.com': parse_x}


def parse(link, channel_username=None, danbooru_auth=None):
    url = urlparse(link.strip())
    parser = SITES.get((url.hostname or '').removeprefix('www.'))
    if url.scheme not in ('http', 'https') or not parser:
        raise ParseError('Поддерживаются только Danbooru, Pixiv и X')
    try:
        post = parser(url, channel_username, danbooru_auth)
    except (KeyError, TypeError, AttributeError):
        raise ParseError('Сайт вернул данные в незнакомом формате') from None
    blocks = ['\n'.join(post['characters']), ' '.join(post['franchises']), post['credit'], post['link']]
    return {**post, 'text': '\n\n'.join(filter(None, blocks))}
