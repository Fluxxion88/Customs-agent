# Деплой на Railway

## Один раз для каждого проекта (production и staging)

### Шаг 1 — Push в GitHub

```bash
git add .
git commit -m "Add DB layer, editable table, analytics page"
git push origin main
```

### Шаг 2 — В Railway Dashboard добавить Postgres

1. Открыть проект в Railway
2. New → Database → PostgreSQL
3. После создания — открыть инстанс → вкладка Variables → скопировать `DATABASE_URL` (начинается с `postgresql://`)

### Шаг 3 — В Railway Dashboard добавить env-переменные сервиса web

Открыть `web` сервис → вкладка Variables → New Variable. Добавить:

| Имя              | Значение                                   |
|------------------|--------------------------------------------|
| `DATABASE_URL`   | (из Postgres-инстанса, шаг 2)              |
| `OPENAI_API_KEY` | (твой ключ OpenAI, начинается с `sk-`)     |
| `ADMIN_PASSWORD` | `kololok10` (или сменить на более сильный) |

После сохранения Railway автоматически передеплоит сервис.

### Шаг 4 — Проверить что миграции прошли

В Deployments → последний деплой → View Logs. Должны увидеть строки:
```
INFO  [alembic.runtime.migration] Running upgrade  -> 8448571f4c7d
INFO  [alembic.runtime.migration] Running upgrade 8448571f4c7d -> a5d8466ee90e
INFO  [alembic.runtime.migration] Running upgrade a5d8466ee90e -> e36cb077ebb6
```

Если увидишь `Target database is not up to date` или ошибку про connection — проверь что DATABASE_URL правильный.

### Шаг 5 — Smoke test

Открыть `https://<your-domain>.up.railway.app/?key=dr-access-2026` — должна открыться платформа.

Открыть `https://<your-domain>.up.railway.app/analyze-of-documents` — браузер запросит логин/пароль:
- Логин: любой
- Пароль: значение из `ADMIN_PASSWORD`

Должна открыться страница аналитики с нулевыми статистиками (БД пустая).

## Создание копии проекта (staging для тестов)

1. New Project в Railway → Deploy from GitHub Repo → выбрать тот же репозиторий
2. Повторить шаги 2-5 выше для нового проекта (отдельный Postgres, отдельные env-переменные)
3. Railway автоматически даст разные домены типа `<project-name>-production.up.railway.app`

Оба проекта деплоятся из одной ветки `main`. Если хочешь чтобы staging деплоился из ветки `dev` — в Settings сервиса измени Source → Branch на `dev`.

## Важные моменты

- На Railway эфемерная FS: папки `outputs/originals/`, `uploads/`, `corrections_uploads/` обнуляются при перезапуске. БД сохраняет всю метаинформацию (включая raw_data строк) — для пилота этого достаточно.
- Если позже потребуется хранить файлы между перезапусками — добавить Railway Volume (5GB бесплатно).
- При смене prompt-файла (`prompts/classify.txt`) хеш версии в БД будет автоматически обновлён.
