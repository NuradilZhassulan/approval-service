# approval-service

Сервис согласования контента (approval requests). Внешние сущности — публикации, пользователи, воркспейсы — представлены только идентификаторами, соседних сервисов нет.

Стек: Python 3.11+, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, SQLite (по умолчанию) / Postgres через `DATABASE_URL`.

## Быстрый старт (локально)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# миграции (обязательно: приложение НЕ создаёт схему само)
alembic upgrade head

# запуск
uvicorn app.main:app --reload
```

БД по умолчанию — SQLite-файл `./data/app.db`. Переопределение:

```bash
export DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/approval
alembic upgrade head
```

## Быстрый старт (Docker)

```bash
docker compose up --build
```

Entrypoint контейнера сам выполняет `alembic upgrade head` перед стартом. Опциональный Postgres: `docker compose --profile postgres up` (и раскомментировать `DATABASE_URL` в `docker-compose.yml`, добавить драйвер `psycopg2-binary` в requirements).

## Тесты

```bash
.venv/bin/python -m pytest
```

## Аутентификация (заглушка)

Сервис доверяет заголовкам (в реальной системе их проставлял бы gateway после проверки JWT):

| Заголовок | Значение |
|---|---|
| `X-Workspace-Id` | воркспейс вызывающего |
| `X-User-Id` | id пользователя |
| `X-Actions` | права через запятую: `approval:read`, `approval:create`, `approval:decide`, `approval:cancel` |

Правила:

- нет/пустой любой из заголовков → **401** `unauthorized`;
- `X-Workspace-Id` ≠ `{workspace_id}` из пути → **403** `workspace_mismatch`;
- нет нужного права → **403** `forbidden` (`GET` → `approval:read`, создание → `approval:create`, approve/reject → `approval:decide`, cancel → `approval:cancel`).

Формат всех ошибок: `{"error": {"code": "...", "message": "..."}}`.

## API

Базовый префикс: `/api/v1/workspaces/{workspace_id}/approval-requests`. Интерактивная документация: `http://localhost:8000/docs`.

### Служебные

```bash
curl http://localhost:8000/health   # liveness: всегда 200 {"status":"ok"}
curl http://localhost:8000/ready    # readiness: проверяет доступность БД (503 если нет)
```

### Создать заявку

`Idempotency-Key` — обязательный заголовок. Повтор с тем же ключом и тем же телом вернёт исходный ответ (дубль не создаётся); тот же ключ с другим телом → **409**.

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests \
  -H 'Content-Type: application/json' \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_1' \
  -H 'X-Actions: approval:create' \
  -H 'Idempotency-Key: 4f0a2b1c-create-post' \
  -d '{
    "sourceType": "publication",
    "sourceId": "pub_42",
    "title": "Пост для проверки",
    "description": "Опционально",
    "reviewerUserIds": ["usr_2", "usr_3"]
  }'
```

`sourceType`: `publication | scenario | edit | external`. `title` — непустой, `reviewerUserIds` — непустой список строк.

### Список (фильтр по статусу, пагинация)

```bash
curl 'http://localhost:8000/api/v1/workspaces/ws_1/approval-requests?status=pending&limit=20&offset=0' \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_1' -H 'X-Actions: approval:read'
```

### Получить одну

```bash
curl http://localhost:8000/api/v1/workspaces/ws_1/approval-requests/apr_<id> \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_1' -H 'X-Actions: approval:read'
```

### Approve (comment опционален)

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests/apr_<id>/approve \
  -H 'Content-Type: application/json' \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_2' -H 'X-Actions: approval:decide' \
  -d '{"comment": "Выглядит хорошо"}'
```

### Reject (reason обязателен)

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests/apr_<id>/reject \
  -H 'Content-Type: application/json' \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_2' -H 'X-Actions: approval:decide' \
  -d '{"reason": "Неверные формулировки"}'
```

### Cancel (reason обязателен)

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests/apr_<id>/cancel \
  -H 'Content-Type: application/json' \
  -H 'X-Workspace-Id: ws_1' -H 'X-User-Id: usr_1' -H 'X-Actions: approval:cancel' \
  -d '{"reason": "Автор отозвал черновик"}'
```

## Статусная модель

`pending → approved | rejected | cancelled`. Финальные статусы неизменяемы: любая попытка перехода из финального состояния → **409** `invalid_state` (в т.ч. повтор того же решения — см. DESIGN.md). Защита продублирована на уровне БД условным `UPDATE ... WHERE status='pending'`.

## Структура проекта

```
app/
  main.py          # приложение, error handlers, access-лог
  api/             # роутеры (health, approval_requests)
  core/            # config, auth-заглушка, errors, logging
  services/        # бизнес-логика (идемпотентность, статусная машина, outbox)
  models.py        # ORM-модели
  schemas.py       # Pydantic-схемы (camelCase API)
migrations/        # alembic
tests/             # pytest
```

Подробности архитектуры — в [DESIGN.md](DESIGN.md).
