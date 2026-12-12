# Architecture — diddi-comms

> Inside view of this module. Read this before touching code.
> Last checked against code: 2026-11-24 (commit 6eabfc5). Anything not checked is marked "not verified".

## 1. Purpose
DiddiComms (also called DiddiConnect) is the communication service of DiddiFree. It owns task chat between the people of a ride or delivery, the audited "call attempt" hand-off to the phone dialer, the user-facing support chat, a realtime WebSocket, and its own audit log and event outbox.
It does NOT own identities (DiddiFreeID), rides/deliveries/orders (DiddiGo, DiddiSend, DiddiFood), support cases (DiddiSupport is the authority; the local `support_cases` table is only a projection), file storage or payment state (`manifests/diddicomms.v1.json`, `ownership`).
It does not place calls itself: it returns a `tel:` link and logs the attempt.

## 2. Stack
- Language: Python >= 3.11 (`pyproject.toml`). Image: `python:3.11-slim` (`Dockerfile`).
- Framework: FastAPI + uvicorn, modular monolith, port 8040 (`app_base/main.py`).
- Database: PostgreSQL 16, SQLAlchemy 2 async + asyncpg (psycopg for Alembic offline URL).
- Migrations: Alembic (`alembic/`), 10 revisions.
- Redis 7: event stream `diddicomms.events`, rate limits, shared worker metrics. Two more Redis connections read other modules' streams.
- HTTP client: httpx. JWT: PyJWT, RS256 through JWKS only (no local HS256 mode).
- Observability: OpenTelemetry OTLP/HTTP traces (`app_base/core/tracing.py`), Prometheus text on `/internal/metrics` (`app_base/core/metrics.py`), JSON logs (`app_base/core/observability.py`).
- AI (off by default): OpenRouter over httpx (`app_base/modules/ai/`).
- Tooling: setuptools + pip (no lock file), ruff, pytest + pytest-asyncio. Docs site: mkdocs (`mkdocs.yml`, `Dockerfile.docs`).

## 3. Layout
| Path | What lives there |
|---|---|
| `app_base/main.py` | App creation, CORS, error handlers, 3 router mounts under `/comms/v1`, `/health`, `/ready`, `/internal/metrics`. |
| `app_base/core/` | Settings, DB engine/session, Redis factories, JWT check (`security.py`), auth dependencies (`auth_deps.py`), S2S token client (`service_tokens.py`), errors, rate limit, metrics, tracing, request id. |
| `app_base/models.py` | Imports every SQLAlchemy model so Alembic metadata is complete. |
| `app_base/modules/conversations/` | Core of the service. `domain.py` (access policy), `application.py` (ensure conversation, send message, read cursor, delivery receipt, support case), `backoffice.py` (operator actions), `safety.py` (mute, abuse report), `infra/` (models, repositories), `presentation/router.py` (all HTTP routes, 1314 lines). |
| `app_base/modules/calls/` | Call attempt creation and client result; `infra/identity_phone.py` reads the number from DiddiFreeID. |
| `app_base/modules/context/` | `CommunicationContext` / `TaskReference` and the HTTP resolver client to owner services (Go, Send). |
| `app_base/modules/support/` | Outbound client to DiddiSupport (`read_client.py`), its factory, the support category catalog. |
| `app_base/modules/events/` | Outbox writer, Redis Stream publisher, inbound consumer, worker entry point (`worker.py`). |
| `app_base/modules/realtime/` | WebSocket `/comms/v1/ws`. |
| `app_base/modules/ai/` | Support AI reply: decision gate + OpenRouter provider. |
| `app_base/modules/audit/` | `audit_events` model and `AuditRecorder`. |
| `app_base/modules/platform/` | `GET /comms/v1/ping`. |
| `alembic/versions/` | 10 migrations (2026-10-09 to 2026-10-28). |
| `manifests/diddicomms.v1.json` | DiddiConnect module manifest: peers, routes, scopes, status. |
| `docs/` | Contracts and plans. `docs/integrations/` (one file per peer), `docs/diddiconnect/` (standard, JSON schema, fixtures, peer manifests), `docs/frontend/` (briefs for the app). |
| `scripts/` | `operational_check.py`, `reconcile_support_cases.py`, `replay_support_events.py`. |
| `tests/` | 30 unit test files, plus `tests/integration/` and `tests/staging/`. No `conftest.py`. |
| `Dockerfile*`, `docker-compose*.yml` | Build and deployment (api, worker, docs, postgres, redis). |

## 4. Layers and rules
Intended shape per module: `presentation/` (router, schemas) → `application.py` (services) → `domain.py` (pure rules) ← `infra/` (models, repositories, HTTP clients).
- Services are plain classes built in the route with the request session, e.g. `SendMessageService(session)`. There is no central DI file.
- Services signal errors with built-in exceptions whose message is the code: `LookupError("X")` → 404, `PermissionError("X")` → 403 or hidden as 404, `ValueError("X")` → 422 or 409. The router maps them to `ApiError`. Keep this pattern.
- All HTTP errors use `ApiError(status, code, message)` and the body `{"error": {"code", "message", "request_id"[, "details"]}}` (`app_base/core/errors.py`).
- One DB transaction per request: `get_session` commits at the end (`app_base/core/database.py`). Audit rows and outbox rows are written in that same transaction.
- Access decisions go through `ConversationAccessPolicy.decide` (`app_base/modules/conversations/domain.py`). Do not re-implement checks in routes.
- Outside clients are built on demand by factories: `resolver_for_owner` (`context/infra/factory.py`) and `diddisupport_read_client` (`support/factory.py`). Services accept them as constructor arguments so tests can inject fakes.
- **Rules are now checked (ticket 164).** `ruff check .` bans `sqlalchemy`, `redis`, `httpx`, `requests`, `fastapi` outside `infra/`, `presentation/`, `core/`, `main.py` (rule TID251, `pyproject.toml`; tests, alembic, scripts always allowed). `tests/test_architecture.py` (static, no DB or Redis) checks: domain imports no framework/settings, application imports no infra/presentation, `redis` only in `core/redis.py`, `core/lifespan.py`, `events/infra/**`, no file over 800 lines. Existing violations are frozen in `tests/architecture_baseline.txt` and the `baseline` block of `per-file-ignores`; a new violation fails, and a fixed one must be removed from the lists.
- Layering is not strict: `application.py` imports infra factories, the router imports repositories, `Settings.owner_service_resolvers` imports from `modules/context`.

## 5. Main flows
1. **Open a task conversation** — `POST /comms/v1/tasks/{owner_service}/{task_type}/{task_id}/conversation`: `conversations/presentation/router.py` (`ensure_task_conversation`) → `EnsureTaskConversationService.ensure` (`conversations/application.py`) → `resolver_for_owner(owner).get_task()` (`context/infra/resolver_client.py`, S2S call to the owner service) → `ConversationAccessPolicy.decide(OPEN_CONVERSATION)` → rows in `conversations` + `conversation_participants`, audit, outbox `comms.conversation.created.v1`. A non-participant gets `404 TASK_NOT_FOUND`.
2. **Send a task message** — `POST /comms/v1/conversations/{id}/messages`: rate limit (`core/rate_limit.py`) → `SendMessageService.send` → owner context is fetched again on every send → policy `MESSAGE` → `messages` + `message_deliveries` + audit + outbox `comms.message.created.v1`. Dedupe key: `(sender, client_message_id)`; same key with another body → `409 MESSAGE_IDEMPOTENCY_CONFLICT`.
3. **Realtime** — outbox rows are published by the worker (`events/worker.py`, `OutboxDispatcher`) to the Redis Stream `diddicomms.events`. `WS /comms/v1/ws?conversation_id=` (`realtime/router.py`) reads that stream with `XREAD` and forwards only 5 event types for that conversation. Reconnect with `after_event_id`; a trimmed cursor gets `resync_required` and close code 4409.
4. **Support chat** — `POST /comms/v1/support/conversations` (or legacy `/support/cases`): rate limits → `SupportCaseService.open_case` → `DiddiSupportReadClient.create_case` then `send_user_message` (`support/read_client.py`) → local `conversations` (type `support`) + `support_cases` projection + outbox `comms.support.case_opened.v1`. Later user messages on that conversation are first written to DiddiSupport, then stored locally. `GET .../messages` for a support conversation reads the list from DiddiSupport, not from the local table.
5. **Inbound events** — the worker runs two `RedisStreamConsumer` instances (`events/consumer.py`): `SupportEventHandler` updates the `support_cases` projection and closes the conversation when the case is resolved; `DiddiSendDeliveryEventHandler` writes an audit row and an outbox event. Dedupe in `processed_events`; after `EVENT_CONSUMER_MAX_ATTEMPTS` the entry goes to the DLQ stream `diddicomms.inbound.dlq`.
6. **Call attempt** — `POST /comms/v1/conversations/{id}/call-attempts`: `CreateCallAttemptService.create` (`calls/application.py`) → owner context → policy `CALL` → target number read from DiddiFreeID by user id (`calls/infra/identity_phone.py`, ticket 555) → `call_attempts` row + audit + outbox → response `dial_action: {"scheme": "tel", ...}`. The app reports back with `.../call-attempts/{attempt_id}/client-result`.
7. **Backoffice operator** — `/comms/v1/backoffice/*`: `require_delegated_operator` (`core/auth_deps.py`) → `BackofficeConversationService` (`conversations/backoffice.py`). Every action is audited with the operator id and reason.
8. **Support AI reply (only if `AI_ENABLED=true`)** — after a support message, a FastAPI background task runs `process_support_ai_message` (`ai/application.py`) → `JevDecisionGate` (`ai/decision_gate.py`) → `OpenRouterClient` (`ai/provider.py`) → `DiddiSupportReadClient.send_ai_message`. That last call fails closed unless `DIDDISUPPORT_AI_MESSAGES_ENABLED=true`.

## 6. Data
- One PostgreSQL database, owned only by this repo, default schema. Managed by Alembic (`alembic/versions/`, `alembic/env.py`). The app never calls `create_all`.
- Tables (from `__tablename__`): `conversations`, `conversation_participants`, `messages`, `message_deliveries`, `conversation_mutes`, `message_abuse_reports`, `support_cases`, `call_attempts` (`conversations/infra/models.py`); `outbox_events`, `processed_events` (`events/infra/models.py`); `audit_events` (`audit/infra/models.py`).
- `support_cases` is a projection of DiddiSupport. Its id is the DiddiSupport case id. Repair script: `scripts/reconcile_support_cases.py`.
- Online migrations use `DATABASE_URL`; offline mode uses `ALEMBIC_DATABASE_URL` (`alembic/env.py`).
- Redis (own instance, key prefix `REDIS_KEY_PREFIX`): streams `diddicomms.events` and `diddicomms.events.dlq` (names are constants in `events/domain.py`), inbound DLQ `diddicomms.inbound.dlq`, rate-limit counters, worker metrics hash `<prefix>:metrics:worker`.
- Other modules' Redis: `SUPPORT_EVENTS_REDIS_URL` and `DIDDISEND_EVENTS_REDIS_URL`. If empty, both fall back to the local Redis (`core/redis.py`).

## 7. Run and test
Commands come from `README.md`, `docker-compose.yml` and `pyproject.toml`. They were not executed during this check.

```bash
cp .env.example .env
docker compose up -d postgres redis      # Postgres on host port 15442, Redis on 16442
alembic upgrade head
uvicorn app_base.main:app --reload --port 8040
python -m app_base.modules.events.worker # outbox + inbound consumers, separate process

pytest -m "not integration and not staging"   # marker names from pyproject.toml; exact selection not verified
pytest                                        # tests/integration needs live Postgres/Redis
ruff check .

python scripts/operational_check.py --strict
python scripts/reconcile_support_cases.py --limit 100
python scripts/replay_support_events.py --event-id <uuid>   # dry run; add --execute only after review
```
- Staging tests (`tests/staging/`) are opt-in through `RUN_STAGING_*` variables; see `docs/STAGING_DIDDICOMMS_DIDDISUPPORT_TESTS.md`.
- No CI workflow exists in the repo (no `.github/` folder).
- The local compose `api` service does not run migrations. The Portainer compose runs `alembic upgrade head` before uvicorn.

## 8. Critical zones — ask before editing (proposed — human to confirm)
| Path | Why it is critical | What breaks if changed wrongly |
|---|---|---|
| `app_base/core/security.py` | `FreeIDTokenVerifier`: RS256, JWKS, issuer, audience, `status == active`. Also the metrics token check. | Every user and service call fails, or forged tokens get in. |
| `app_base/core/auth_deps.py` | `require_current_user`, `require_service_token` (scope, `X-Client-ID`), `require_delegated_operator` (subject `service:diddiadmin`, actor, reason). `AuthenticatedUser` is a graph god node. | All protected routes; a backoffice caller could act without an audited operator. |
| `app_base/core/service_tokens.py` | Gets and caches client-credentials tokens from DiddiFreeID. | Every call to DiddiGo, DiddiSend and DiddiSupport fails. |
| `app_base/modules/conversations/domain.py` | `ConversationAccessPolicy`: who may open, write, call, read. God node (38 edges). | Strangers read or write private chats, or real participants are locked out. |
| `app_base/modules/context/domain.py`, `app_base/modules/context/infra/resolver_client.py` | `CommunicationContext` / `TaskReference` (god nodes) and the parsing of the DiddiGo and DiddiSend context contracts. | Chat and call authorisation for every ride and delivery. |
| `app_base/modules/support/read_client.py` | Contract with DiddiSupport: paths, payloads, idempotency keys, AI authorship guard. | Support cases not created, user messages lost, or an AI reply stored as a user message. |
| `app_base/modules/events/domain.py`, `app_base/modules/events/infra/redis_streams.py`, `app_base/modules/events/worker.py` | Stream names and the envelope of published events; outbox dispatch with row locking and DLQ. | The WebSocket goes silent; events lost or published twice. |
| `app_base/modules/events/consumer.py` | Inbound envelope parsing, dedupe, DLQ, support projection, closing of support conversations. | Support status stays wrong; poison messages loop or are dropped. |
| `app_base/modules/realtime/router.py` | WebSocket auth, participant check, forwarded event types, close codes, connection limits. | Live chat in the mobile app; possible leak of events to non-participants. |
| `app_base/modules/conversations/presentation/router.py` | All public and S2S routes, request/response schemas, scope names, error-code mapping. | The mobile app and DiddiAdmin break. |
| `alembic/versions/`, `alembic/env.py`, `app_base/models.py` | Schema history. Migrations run at container start on Portainer. | A bad migration blocks startup or damages data. |
| `app_base/core/settings.py`, `app_base/core/errors.py` | Env var names and startup guards; `ApiError` (top god node, 81 edges) and the error body shape. | A renamed field silently drops a deployed variable; every error response changes. |
| `manifests/diddicomms.v1.json`, `docs/diddiconnect/diddiconnect.module.v1.schema.json` | Declared contract (peers, routes, scopes); checked by `tests/test_diddiconnect_manifests.py`. | Contract drifts from code; manifest tests fail. |
| `Dockerfile`, `docker-compose.portainer.yml` | Build, start command, env var wiring for the `diddicomms` stack (branch `main`). | Staging deployment fails or runs with missing variables. |

An agent must NOT edit these without `critical_approved: yes` in the ticket (see `coord/PROTOCOL.md`).

## 9. Known debt and traps
- **No offline auth mode.** Without `IDENTITY_JWKS_URL` every protected route returns `503 IDENTITY_JWKS_NOT_CONFIGURED`. Tests fake the verifier.
- **A new `PyJWKClient` is built on every token check** (`core/security.py`), so the JWKS key cache is not reused between requests.
- **User tokens are checked without audience** (`require_audience=False`). Service tokens must have audience `diddicomms`. Intentional: DiddiFreeID user tokens carry no `aud` claim (`diddifree-auth/INTEGRATIONS.md`).
- **Owner context is fetched on every action** (send, read history, call, open). There is no cache. If the owner service is slow or down, task chat stops (`503 CONTEXT_RESOLVER_UNAVAILABLE`).
- **Non-participants get 404, not 403**, on purpose (`TASK_NOT_FOUND`, `CONVERSATION_NOT_FOUND`), to hide that the resource exists.
- **Support messages have two sources.** They are stored locally on send, but listed from DiddiSupport. `sequence` in that list is just the position in the remote list.
- **Four deprecated routes always return 410** (`/support/cases/{id}/assign`, `/priority`, `/messages` POST, `/resolve`). The matching service methods (`assign_case`, `update_priority`, `resolve_case`, `send_agent_message` in `conversations/application.py`) have no caller in `app_base/`.
- **DiddiSend calls.** The number now comes from DiddiFreeID, so redacted phones in the Send context no longer block calls. Not tested on staging.
- **DiddiSend event filter is mostly dead.** Of its five names only `delivery.failed` is published by DiddiSend (see `INTEGRATIONS.md` section 5).
- **`DiddiSendDeliveryEventHandler` only records.** It writes an audit row and re-publishes `comms.delivery.event.received.v1`. Nothing in this repo consumes that event.
- **AI replies run as in-process background tasks.** They are lost if the API restarts. With `AI_ENABLED=true` but `DIDDISUPPORT_AI_MESSAGES_ENABLED=false`, the reply is generated and then rejected (`DIDDISUPPORT_AI_MESSAGE_CONTRACT_MISSING`).
- **WebSocket limits are per process** (`ConnectionRegistry` is in memory). Each socket opens its own Redis connection and reads the whole stream, then filters.
- **Unused settings.** `MESSAGE_RETENTION_DAYS` and `TASK_CONVERSATION_GRACE_MINUTES` are defined but not read anywhere in `app_base/` or `scripts/`.
- **`API_PREFIX` is locked** to `/comms/v1` by a settings validator.
- **`.env.example` drift.** It has no `DIDDISEND_EVENTS_*` variables, and its sample resolver scope for DiddiSend (`diddisend:comms-task:read`) differs from the manifest (`diddisend:comms:delivery-context:read`).
- **Docs drift.** `docs/integrations/README.md` lists DiddiSend as "Proposed" while the manifest says "partial" and the code has the parser and the consumer. The manifest says DiddiSupport does not publish its event stream yet; see `INTEGRATIONS.md` section 5.
- **Rollback rule.** Stop API and worker before an Alembic downgrade. A newer worker on an older schema is unsupported (`README.md`).

## 10. Graph
`graphify-out/GRAPH_REPORT.md` = overview. Ask the graph instead of re-reading files:
`graphify query "<question>"`, `graphify explain "<Symbol>"`, `graphify path "A" "B"`.
The graph was built from commit `6eabfc5f`. God nodes: `ApiError`, `CommunicationContext`, `ConversationRepository`, `TaskReference`, `AuditEventDraft`, `ConversationAccessPolicy`, `OutboxEventDraft`, `AuthenticatedUser`.

## 10. Request correlation (tickets 180, 234; standard section 10)
The block is the skeleton folder `app_base/core/observability/`, copied as is (only import prefixes differ; do not edit it, fix the skeleton instead).
| Piece | Where |
|---|---|
| P1 incoming, P3 access line | `observability/request_logging.py` (pure ASGI, outside the error middleware, so crash 500s carry `X-Request-ID`) |
| P2 store | `observability/context.py` (one ContextVar) |
| P3 logs | `observability/logging.py`; repo addition `core/log_detail.py` (`CommsLogFormatter`: safe extras, phone and body redaction) until skeleton ticket 345 |
| P4 outgoing | `observability/http_client.py` patches httpx `send` (every client; D9 allow-list point `_propagate_to`) |
| P5 async | `observability/async_context.py`: `OutboxWriter` stores `request_id`/`traceparent`/`tracestate` under `_ctx` in the row payload; the worker strips it with `pop_context` before publishing (envelope keys `traceparent`/`tracestate` stay); the consumer uses `processing_context` (ticket 201); `execution_context("worker_cycle")` per worker loop |
| P6 tracing | `observability/tracing.py` (OTLP, ParentBased 10 % in production); repo addition `core/tracing.py` adds Redis and SQLAlchemy spans |
Migration 0011 added `outbox_events.traceparent`; 0012 drops it (decision: no column, ids live in `_ctx`).
