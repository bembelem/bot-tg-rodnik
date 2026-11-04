# Запуск на своем сервере (VDSina или любой VPS)

Бот, форма и админка работают одним контейнером (`Dockerfile`), перед ним Caddy с HTTPS (`Caddyfile`). Все собирается `docker-compose.yml`.

## 1. Сервер

- Ubuntu 24.04, 1 CPU, от 1 ГБ памяти (приложению нужно около 200 МБ), регион Москва.
- При создании добавьте свой SSH-ключ.
- Запишите IP сервера.

## 2. Docker

```bash
ssh root@<IP>
curl -fsSL https://get.docker.com | sh
```

## 3. Код

Репозиторий приватный, поэтому серверу нужен ключ только на чтение:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ""
cat ~/.ssh/github_deploy.pub
```

Публичный ключ добавьте в GitHub: репозиторий → Settings → Deploy keys → Add deploy key, без галочки записи. Затем:

```bash
printf 'Host github.com\n  IdentityFile ~/.ssh/github_deploy\n' >> ~/.ssh/config
git clone git@github.com:bembelem/bot-tg-rodnik.git ~/bot-tg-rodnik
cd ~/bot-tg-rodnik
```

## 4. Настройки

```bash
cp .env.example .env
nano .env
```

Обязательно:

- `BOT_TOKEN`, `ADMIN_IDS`, `MAX_BOT_TOKEN`, `MAX_ADMIN_IDS`;
- `ADMIN_PANEL_USER`, `ADMIN_PANEL_PASSWORD`, `ADMIN_PANEL_SECRET`;
- `DOMAIN`: свой домен или бесплатный `<IP>.sslip.io` (например `203.0.113.5.sslip.io`), Caddy сам получит сертификат;
- `WEBAPP_URL=https://<DOMAIN>/webapp/`.

`DB_URL` задавать не нужно: `docker-compose.yml` кладет базу в `~/bot-tg-rodnik/data`.

С российских серверов основной адрес `api.telegram.org` часто недоступен. `docker-compose.yml` направляет бота на `149.154.167.220`; если и он перестанет отвечать, найдите рабочий адрес из сети Telegram (149.154.160.0/20, 91.108.4.0/22) и задайте его в `.env` как `TELEGRAM_API_IP`.

## 5. Запуск

Перед запуском остановите бота в других местах (Amvera, локальный запуск): один Telegram-бот не может работать в двух местах сразу.

```bash
docker compose up -d --build
docker compose logs -f bot
```

В логе должны быть `BOOT`, миграции, «Telegram-бот запущен» и «MAX бот запущен». Проверка снаружи: `https://<DOMAIN>/health`.

## 6. Автодеплой

`.github/workflows/deploy.yml` при пуше в `main` заходит на сервер по SSH, делает `git pull` и `docker compose up -d --build`. В GitHub: Settings → Secrets and variables → Actions:

- `VPS_HOST`: IP сервера;
- `VPS_USER`: `root` или ваш пользователь;
- `VPS_SSH_KEY`: приватный ключ, которым GitHub зайдет на сервер. Создайте отдельный (`ssh-keygen -t ed25519 -f deploy_key -N ""`), публичную часть допишите на сервере в `~/.ssh/authorized_keys`.

Без этих секретов шаг деплоя пропускается.

## Обслуживание

- Логи: `docker compose logs -f bot`.
- Перезапуск: `docker compose restart bot`.
- Копия базы: `cp data/db.sqlite3 ~/backup-$(date +%F).sqlite3`, при остановленном боте или в тихое время.
