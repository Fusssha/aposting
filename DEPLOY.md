# Деплой APosting на сервер (бесплатный HTTPS, без покупки домена)

Бот и Mini App — **один процесс**, разворачиваем всё на одном сервере.
HTTPS для Mini App — бесплатно: поддомен DuckDNS + сертификат Let's Encrypt.

Предполагается Ubuntu/Debian с доступом `ssh root@IP` (или пользователь с `sudo`).
Дальше `IP` — адрес сервера, `ВАШ-ПОДДОМЕН` — имя из DuckDNS.

---

## 0. Бесплатный поддомен (DuckDNS)

1. Зайдите на https://www.duckdns.org, войдите (Google/GitHub).
2. Придумайте поддомен, например `aposting-nick` → получится `aposting-nick.duckdns.org`.
3. В поле **current ip** впишите IP вашего сервера, нажмите **update**.
   (Либо один раз с сервера: `curl "https://www.duckdns.org/update?domains=ВАШ-ПОДДОМЕН&token=ВАШ-ТОКЕН&ip="`.)

Проверка: `ping ВАШ-ПОДДОМЕН.duckdns.org` должен показать ваш IP.

---

## 1. Система и зависимости

```bash
ssh root@IP
apt update && apt -y upgrade
apt -y install python3 python3-venv python3-pip nginx certbot python3-certbot-nginx rsync
```

Python нужен 3.10+ (подойдёт системный на Ubuntu 22.04/24.04).

Отдельный пользователь для сервиса (в базе — сессии аккаунтов, лучше не root):

```bash
adduser --system --group --home /opt/aposting aposting
```

---

## 2. Загрузить файлы проекта

С вашего компьютера (из папки проекта `tgcaster/`), не копируя `.venv` и локальные данные:

```bash
rsync -av --exclude .venv --exclude data --exclude media --exclude __pycache__ \
      ./  root@IP:/opt/aposting/
```

(Либо `git clone`, если проект в репозитории.)

На сервере:

```bash
chown -R aposting:aposting /opt/aposting
cd /opt/aposting
sudo -u aposting python3 -m venv .venv
sudo -u aposting .venv/bin/pip install --upgrade pip
sudo -u aposting .venv/bin/pip install -r requirements.txt
```

---

## 3. Настроить .env

```bash
sudo -u aposting cp .env.example .env
sudo -u aposting nano .env
```

Заполните:

```
BOT_TOKEN=...            # от @BotFather
API_ID=...              # с my.telegram.org
API_HASH=...
ADMIN_IDS=              # можно пусто
PRIVATE_ONLY=1

WEBAPP_URL=https://ВАШ-ПОДДОМЕН.duckdns.org
WEB_HOST=127.0.0.1      # слушаем только локально — наружу смотрит nginx
WEB_PORT=8080
```

Важно: `WEB_HOST=127.0.0.1` (не 0.0.0.0) — чтобы приложение не торчало в интернет
напрямую, а только через nginx.

---

## 4. nginx + HTTPS

```bash
# конфиг сайта (в репозитории: deploy/nginx-aposting.conf)
cp /opt/aposting/deploy/nginx-aposting.conf /etc/nginx/sites-available/aposting
sed -i 's/ВАШ-ПОДДОМЕН/aposting-nick/g' /etc/nginx/sites-available/aposting   # ваш поддомен!
ln -s /etc/nginx/sites-available/aposting /etc/nginx/sites-enabled/aposting
nginx -t && systemctl reload nginx

# бесплатный сертификат Let's Encrypt — certbot сам допишет HTTPS и редирект
certbot --nginx -d ВАШ-ПОДДОМЕН.duckdns.org --non-interactive --agree-tos -m ваша@почта.ru
```

Проверка: откройте `https://ВАШ-ПОДДОМЕН.duckdns.org/` в браузере — увидите форму
APosting (с подставленным брендом, уже без `{{...}}`). Ввод номера пока даст
ошибку авторизации — это нормально, форму нужно открывать из бота.

---

## 5. systemd — держать бота+вебапп запущенными

```bash
cp /opt/aposting/deploy/aposting.service /etc/systemd/system/aposting.service
systemctl daemon-reload
systemctl enable --now aposting
systemctl status aposting          # должно быть active (running)
journalctl -u aposting -f          # живые логи
```

В логах: «Бот запущен (публичный)» и «Mini App веб-сервер слушает 127.0.0.1:8080».

---

## 6. Проверка

1. Напишите боту `/start` → «Аккаунты» → «➕ Добавить аккаунт» — откроется Mini App.
2. Номер → код (вводится в форме!) → 2FA → название. Бот пришлёт подтверждение.
3. Дальше: чаты, сообщения, рассылка.

---

## Обновление кода потом

```bash
rsync -av --exclude .venv --exclude data --exclude media --exclude __pycache__ \
      ./  root@IP:/opt/aposting/
ssh root@IP 'chown -R aposting:aposting /opt/aposting && \
  sudo -u aposting /opt/aposting/.venv/bin/pip install -r /opt/aposting/requirements.txt && \
  systemctl restart aposting'
```

## Если что-то не так

- **Форма не открывается / сертификат** — проверьте, что DuckDNS указывает на IP
  сервера и что порт 80 и 443 открыты (firewall/облачная security group).
- **502 Bad Gateway** — приложение не запущено или слушает не тот порт:
  `systemctl status aposting`, `journalctl -u aposting -e`.
- **В форме 404 на /api/** — значит открыли статикой мимо приложения; `WEBAPP_URL`
  должен указывать на этот сервер (nginx → 127.0.0.1:8080), а не на файловый хостинг.
- **`{{APP_NAME}}` в тексте** — страницу отдал не наш Python-сервер. Та же причина.
