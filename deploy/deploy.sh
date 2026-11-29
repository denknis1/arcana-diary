#!/usr/bin/env bash
# Деплой: код из main → пароль стенда → API и миграции → сборка сайта → остальные контейнеры → проверка индексации.
# API раньше сайта (этап 8.3): страницы новой тиражки не должны выйти раньше API и миграции, которые их обслуживают.
set -euo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"  # до любого cd
ROOT="$(cd "$(dirname "$SELF")/.." && pwd)"
cd "$ROOT"
before="$(sha256sum "$SELF")"
git pull --ff-only
# git pull мог заменить сам deploy.sh: тогда запускаем свежую версию (один раз), иначе новые строки не сработают
if [ -z "${DEPLOY_REEXEC:-}" ] && [ "$before" != "$(sha256sum "$SELF")" ]; then
  DEPLOY_REEXEC=1 exec "$SELF" "$@"
fi
deploy/gen-stage-auth.sh
cd deploy
docker compose up -d --build api
# Миграции идут в фоне при старте API: ждём, пока API отвечает на /health и все файлы api/migrations записаны
# в schema_migrations (проверка внутри контейнера, DATABASE_URL берётся из его окружения). Не дождались — деплой провален.
MIGRATED_CHECK='import glob, os, sys, urllib.request, psycopg
urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3).read()
want = {os.path.basename(p)[:-4] for p in glob.glob("/srv/migrations/*.sql")}
with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
    have = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
sys.exit(0 if want and want <= have else 1)'
migrated=""
for attempt in $(seq 1 60); do
  if docker compose exec -T api python -c "$MIGRATED_CHECK" >/dev/null 2>&1; then migrated=1; break; fi
  echo "API или миграции ещё не готовы (попытка $attempt из 60), жду 5 секунд"
  sleep 5
done
if [ -z "$migrated" ]; then
  echo "API не поднялся или миграции не применены за 5 минут — деплой провален, сайт не собирался" >&2
  exit 1
fi
cd ..
deploy/build-site.sh
cd deploy
docker compose up -d --build
# одиночный bind-mount Caddyfile держит старый файл после git pull: при отличии пересоздаём Caddy, иначе reload
if docker compose exec -T caddy cat /etc/caddy/Caddyfile | cmp -s - Caddyfile; then
  docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
else
  docker compose up -d --force-recreate caddy
fi
# Первый выпуск сертификата Let's Encrypt может занять до минуты.
for attempt in 1 2 3 4 5 6; do
  if ./check-indexing.sh; then exit 0; fi
  echo "Попытка $attempt не прошла, жду 10 секунд"
  sleep 10
done
echo "Проверка индексации не прошла — деплой считается проваленным"
exit 1
