# YMD Web

Веб-интерфейс для [`yandex-music-downloader`](https://github.com/llistochek/yandex-music-downloader).

## Что умеет

- Вход по логину и паролю. При первом запуске из `.env` создаётся администратор.
- Администратор сам создаёт пользователей и раздаёт права — кнопка «Пользователи» в шапке.
- У каждого пользователя — изолированные задачи, настройки, токен и каталог загрузок.
- Токен Яндекс.Музыки лежит в SQLite зашифрованным; в интерфейсе он никогда не показывается целиком.
- Ссылки на трек, альбом, артиста и плейлист — всё это понимается без дополнительных ритуалов.
- Пакетная загрузка: список построчно в поле или файл `.txt`/`.csv`.
- Результат конвертируется в MP3 320 kbps через `ffmpeg` (битрейт можно изменить).
- Имя файла всегда предсказуемое: `Исполнитель - Название трека (Альбом).mp3`. Всё остальное уходит в теги.
- Обложка по умолчанию встраивается в файл; режим «все треки в одну папку» тоже соблюдает тот же порядок имён.
- Всё из оригинального загрузчика: качество, тексты и LRC, обложки, skip-existing, only-music, stick-to-artist, сетевые задержки и повторы.
- Текст песни сохраняется в тегах (`USLT`/`©lyr`/`lyrics`), LRC остаётся отдельным `.lrc`-файлом. При конвертации в MP3 и текст, и обложка переносятся в результат.

## Первый запуск

```bash
cp .env.example .env   # обязательно задайте SECRET_KEY и пароль администратора
docker compose up -d --build
```

Откройте <http://localhost:8008>. Сервис слушает порт `8008`; если вы ставите его на отдельной машине, подставьте её адрес.

По умолчанию создаётся пользователь `admin` / `admin`. Для рабочего использования замените пароль в `.env` — и не забудьте про секрет. Новых пользователей впоследствии создаёт администратор прямо в интерфейсе.

## Настройки окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DOWNLOAD_DIR` | `/downloads` | Корень загрузок внутри контейнера |
| `DATA_DIR` | `/data` | Папка с SQLite-базой |
| `SECRET_KEY` | `dev-only-change-me` | Секрет сессий и ключ шифрования токенов |
| `ADMIN_USERNAME` | `admin` | Логин первого администратора |
| `ADMIN_PASSWORD` | `admin` | Пароль первого администратора |
| `COOKIE_SECURE` | `false` | `Secure`-флаг cookie; включите, если работаете через HTTPS |
| `MAX_LOG_LINES` | `2000` | Сколько строк лога хранить в задаче |
| `JOB_RETENTION` | `200` | Сколько завершённых задач хранить на пользователя |
| `IMAGE_NAME` | `yamd-web:local` | Образ в `docker-compose.yml`; можно указать образ с Docker Hub |

Пример `.env`:

```env
SECRET_KEY=long-random-secret
ADMIN_USERNAME=admin
ADMIN_PASSWORD=strong-password
COOKIE_SECURE=false
```

## Готовый образ с Docker Hub

Файл [`docker-compose.hub.yml`](docker-compose.hub.yml) — минимальный вариант без сборки: образ тянется с Docker Hub, все переменные прописаны прямо в файле, `.env` не нужен.

```bash
docker compose -f docker-compose.hub.yml up -d
```

```yaml
# docker compose -f docker-compose.hub.yml up -d

services:
  ymd-web:
    image: artyvr/yamd-web:latest
    pull_policy: always
    ports:
      - "8008:8008"
    environment:
      DOWNLOAD_DIR: /downloads
      DATA_DIR: /data
      SECRET_KEY: change-me-in-production-please
      ADMIN_USERNAME: admin
      ADMIN_PASSWORD: admin
      COOKIE_SECURE: "false"
    volumes:
      - ./downloads:/downloads
      - ./data:/data
    restart: unless-stopped
```

Если логин на Docker Hub отличается от `artyvr`, замените его в поле `image`. Перед публичным доступом поменяйте `SECRET_KEY` и `ADMIN_PASSWORD`.

## Локальный запуск

Понадобятся Python 3.11+ и `ffmpeg`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p downloads data
DOWNLOAD_DIR=./downloads DATA_DIR=./data uvicorn app.main:app --host 0.0.0.0 --port 8008
```

## Для разработки

```bash
pip install -r requirements-dev.txt
ruff check app tests
pytest
```

## Как это выглядит в деле

1. Войдите как администратор и создайте пользователей в разделе «Пользователи».
2. Один раз сохраните токен Яндекс.Музыки в поле «Токен».
3. Вставьте одну ссылку или список построчно — либо загрузите файл со ссылками.
4. Выберите качество и нужные опции, нажмите «Начать загрузку».
5. Прогресс и логи смотрите в панели задач, готовые файлы — в панели «Файлы».

Настройки запоминаются между загрузками, поэтому привычный набор опций не придётся вводить заново каждый раз.

## Устройство

```text
app/
  api/          # FastAPI-роутеры, зависимости, сериализаторы
  services/     # разбор ссылок, очередь загрузок, конвертация
  static/       # компактный UI: SVG-иконки, светлая и тёмная темы
  config.py     # настройки из окружения
  db.py         # SQLite
  security.py   # хэширование паролей, сессии, шифрование токенов
  schemas.py    # Pydantic-схемы
  types.py      # типы строк БД
  main.py       # само приложение
```

## О безопасности

- Пароли хранятся как PBKDF2-HMAC-SHA256 с солью; новых пользователей создаёт только администратор.
- Сессии — подписанные cookie с `httponly` и `samesite=lax`; флаг `secure` включается при HTTPS.
- Токен Яндекс.Музыки шифруется через Fernet, ключ выводится из `SECRET_KEY`.
- Если сервис смотрит в интернет, задайте собственный `SECRET_KEY`, включите `COOKIE_SECURE` и спрячьте его за HTTPS/reverse proxy.

## Небольшая оговорка

Проект не имеет отношения к Яндеку. Пользуйтесь им в соответствии с правилами сервиса — и берегите свою музыку.

## Лицензия

MIT — см. [LICENSE](LICENSE).
