# Сервер с HTTPS и DuckDNS (Ubuntu)

Нужен VPS с Ubuntu вне России: из российских сетей `api.telegram.org` часто недоступен.

## 1. DuckDNS
На https://www.duckdns.org создайте поддомен и впишите в поле `current ip` адрес сервера.
Далее вместо `ИМЯ.duckdns.org` подставляйте свой адрес.

## 2. Программы и код

    sudo apt update
    sudo apt install -y git python3-venv caddy
    sudo useradd --system --create-home --home-dir /opt/alums --shell /usr/sbin/nologin alums
    sudo -u alums git clone https://github.com/midlfordmg/post-planer.git /opt/alums/app
    sudo -u alums python3 -m venv /opt/alums/app/.venv
    sudo -u alums /opt/alums/app/.venv/bin/pip install -r /opt/alums/app/requirements.txt

Если ветка уже слита в main, уберите `-b claude/backend`.

## 3. Служба: `sudo nano /etc/systemd/system/alums.service`

    [Unit]
    Description=Alums
    After=network-online.target
    Wants=network-online.target

    [Service]
    User=alums
    WorkingDirectory=/opt/alums/app
    Environment=COOKIE_SECURE=1
    Environment=ALLOW_REGISTRATION=1
    ExecStart=/opt/alums/app/.venv/bin/python main.py
    Restart=always

    [Install]
    WantedBy=multi-user.target

Запуск:

    sudo systemctl daemon-reload
    sudo systemctl enable --now alums
    sudo systemctl status alums

## 4. HTTPS
Замените всё содержимое `/etc/caddy/Caddyfile` на:

    ИМЯ.duckdns.org {
        reverse_proxy 127.0.0.1:5000
    }

Затем:

    sudo ufw allow OpenSSH
    sudo ufw allow 80,443/tcp
    sudo ufw enable
    sudo systemctl reload caddy

Caddy сам получит и будет продлевать сертификат. Порты 80 и 443 должны быть открыты и у хостера.

## 5. Закрыть регистрацию
Откройте сайт, зарегистрируйтесь, затем поставьте `ALLOW_REGISTRATION=0` в службе и выполните:

    sudo systemctl daemon-reload
    sudo systemctl restart alums

## Обслуживание
Обновление:

    sudo -u alums git -C /opt/alums/app pull
    sudo -u alums /opt/alums/app/.venv/bin/pip install -r /opt/alums/app/requirements.txt
    sudo systemctl restart alums

Логи: `journalctl -u alums -f` и `journalctl -u caddy -f`.

Регулярно копируйте `database.db` и папку `static/uploads` из `/opt/alums/app`.
