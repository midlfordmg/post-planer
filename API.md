# Маршруты

Все `/api/...` требуют входа. Ошибка: не-2xx статус и `{"status": "error", "message": "..."}`.

| Метод и путь | Запрос | Ответ |
|---|---|---|
| `GET /api/channels` | — | `[{id, name, link, avatar}]` |
| `POST /api/channels` | `{link, channel_id}` | канал |
| `GET /api/channels/<id>/posts?year=&month=` | — | `[{id, year, month, day, hour, text, photos, error}]` |
| `POST /api/channels/<id>/posts` | `{year, month, day, hour, text, photos}` | пост |
| `PUT /api/posts/<id>` | то же | пост |
| `DELETE /api/posts/<id>` | — | `{}` |
| `POST /api/parse` | `{url, channel}` | `{text, photos, characters, franchises, credit, link}` |
| `POST /api/upload` | multipart, поле `file` | `{url}` |

`photos` — только адреса вида `/static/uploads/<имя>.jpg`, которые вернули `parse` или `upload`.
