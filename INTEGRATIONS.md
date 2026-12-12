# Integrations — diddi-comms

> Outside view: how this module talks to the other DiddiFree modules.
> Everything in "Exposes" is a **contract**. Changing it follows the contract-change rule in `coord/PROTOCOL.md`.
> Last checked against code: 2026-12-12 (shop as owner, food, scope, ticket 555); 2026-11-24 (commit 6eabfc5). Mark anything unsure as "not verified".

Consumers were checked by reading sibling folders under `D:\DIDDI-DEV` (read-only) and cross-checked against each sibling's `INTEGRATIONS.md`. Paths in a sibling repo are written as `<repo>/<path>`. All routes below sit under the fixed prefix `/comms/v1` unless they start with `/health`, `/ready` or `/internal`.

## 1. Exposes (others depend on this)

### HTTP / WebSocket APIs
| Endpoint or group | Auth (user JWT / S2S / none) | Known consumers | Defined in (file) |
|---|---|---|---|
| `GET /health`, `GET /ready` | none | test harness (`tests/config/environments.yaml`, `tests/modules/diddicomms/`); `diddi-observe` lists `diddicomms` in `registry/services.json` (state `inventoried`) | `app_base/main.py` |
| `GET /comms/v1/ping` | none | not verified (only a scratch script in `diddi-admin/.scratch/`) | `app_base/modules/platform/presentation/router.py` |
| `GET /internal/metrics` | static bearer (`METRICS_BEARER_TOKEN`) | `diddi-observe` (its `INTEGRATIONS.md` lists a metrics scrape of this path with a token from `METRICS_TOKENS_JSON`; its `registry/services.json` still shows `metrics.enabled: false`; live scraping not verified) | `app_base/main.py`, `app_base/core/security.py` |
| `POST /tasks/{owner_service}/{task_type}/{task_id}/conversation` | user JWT | `diddifree-frontend` (`packages/network/lib/src/comms/task_comms_api.dart`) | `app_base/modules/conversations/presentation/router.py` |
| `POST` and `GET /conversations/{id}/messages` | user JWT | `diddifree-frontend` (same file; also used for support chat in `support_comms_api.dart`) | same file |
| `POST /conversations/{id}/read`, `PUT /conversations/{id}/mute` | user JWT | `diddifree-frontend` | same file |
| `POST /conversations/{id}/messages/{message_id}/delivery`, `.../reports` | user JWT (`reports` needs `Idempotency-Key`) | `diddifree-frontend` (`task_comms_api.dart`) | same file |
| `POST /conversations/{id}/call-attempts`, `POST .../call-attempts/{attempt_id}/client-result` | user JWT (`Idempotency-Key` required on create) | `diddifree-frontend` (`task_comms_api.dart`) | same file; logic in `app_base/modules/calls/application.py` |
| `POST` and `GET /support/conversations`, `GET /support/categories` | user JWT (`Idempotency-Key` required on POST) | `diddifree-frontend` (`support_comms_api.dart`) | same file; catalog in `app_base/modules/support/categories.py` |
| `POST /support/cases` (older form of opening support) | user JWT + `Idempotency-Key` | not verified (not found in `diddifree-frontend`) | same file |
| `WS /ws?conversation_id=<uuid>[&after_event_id=<stream id>]` | user JWT: `Authorization: Bearer` header, or subprotocols `diddicomms.v1` + `diddicomms.auth.<token>` | `diddifree-frontend` (`packages/network/lib/src/comms/comms_realtime.dart`, sends the `Authorization` header) | `app_base/modules/realtime/router.py` |
| `POST /backoffice/tasks/{owner_service}/{task_type}/{task_id}/conversation`, `GET /backoffice/conversations/{id}/messages` | S2S, subject `service:diddiadmin`, scope `diddicomms:backoffice:read`, plus operator headers | `diddi-admin` (`backend/app/modules/integrations/adapters.py` `DiddiCommsAdapter`, `backend/app/modules/diddicomms.py`) | `app_base/modules/conversations/presentation/router.py`, `conversations/backoffice.py` |
| `POST /backoffice/conversations/{id}/messages`, `POST /backoffice/conversations/{id}/call-attempts` | S2S, subject `service:diddiadmin`, scope `diddicomms:backoffice:write`, plus operator headers | `diddi-admin` (same files) | same files |
| `GET /support/cases`, `GET /support/cases/{id}`, `GET /support/cases/{id}/messages` | S2S, any service subject, scope `diddicomms:support-cases:read` | not verified (only a scratch script in `diddi-admin/.scratch/`) | `app_base/modules/conversations/presentation/router.py` |
| `POST /support/cases/{id}/assign`, `PATCH .../priority`, `POST .../messages`, `POST .../resolve` | S2S, scopes `diddicomms:support-cases:write` / `diddicomms:messages:write` | none. Deprecated: they always answer `410 DIDDISUPPORT_BACKOFFICE_REQUIRED` | same file |

Contract source of truth: the code in `app_base/modules/conversations/presentation/router.py` (Pydantic schemas with `extra="forbid"`) and the runtime `/openapi.json`. Declared contract: `manifests/diddicomms.v1.json`. Human-readable: `docs/frontend/DIDDICOMMS_FRONTEND_CONVERSATIONS_API.md`, `docs/integrations/*.md`, `docs/DIDDISUPPORT_GATEWAY_CONTRACT.md`, `docs/CONTEXT_RESOLVER_CONTRACT.md`. There is no generated OpenAPI file in the repo.

WebSocket details that clients rely on:
- Server messages: `{"type": "heartbeat"}`, `{"type": "resync_required", ...}`, and events `{event_id, event_type, event_version, payload}`.
- Forwarded event types: `comms.message.created.v1`, `comms.message.delivered.v1`, `comms.message.read.v1`, `comms.support.message.created.v1`, `comms.conversation.read_cursor_changed.v1`.
- Close codes: 4401 (bad token), 4403 (not allowed / bad params), 4429 (connection limit), 4400 (bad cursor), 4409 (cursor trimmed), 4408 (idle).

### Events published
| Stream / topic | Event name | Payload defined in | Known consumers |
|---|---|---|---|
| Redis Stream `diddicomms.events` (constant in `app_base/modules/events/domain.py`) | `comms.conversation.created.v1` | `conversations/application.py`, `conversations/backoffice.py` | none outside this repo |
| same | `comms.message.created.v1`, `comms.message.delivered.v1`, `comms.message.read.v1`, `comms.conversation.read_cursor_changed.v1` | `conversations/application.py`, `conversations/backoffice.py` | this repo's WebSocket only |
| same | `comms.support.case_opened.v1`, `comms.support.case_resolved.v1`, `comms.support.message.created.v1` | `conversations/application.py`, `events/consumer.py` | this repo's WebSocket (message event only) |
| same | `comms.call_attempt.created.v1`, `comms.call_attempt.client_result_recorded.v1` | `calls/application.py` | none found |
| same | `comms.message.abuse_reported.v1` | `conversations/safety.py` | none found |
| same | `comms.delivery.event.received.v1` | `events/consumer.py` (`DiddiSendDeliveryEventHandler`) | none found |
| `diddicomms.events.dlq` | failed outbox events, plus field `failure_reason` | `events/infra/redis_streams.py` | humans / ops |
| `diddicomms.inbound.dlq` (`INBOUND_EVENTS_DLQ_STREAM`) | `source_stream`, `source_stream_id`, `failure_type` | `events/consumer.py` | humans / ops; `scripts/replay_support_events.py` (not read in detail) |

- Stream entry fields: `event_id`, `event_type`, `event_version`, `aggregate_version`, `occurred_at`, `producer` (`diddicomms`), `aggregate_type`, `aggregate_id`, `correlation_id`, `causation_id`, `payload` (compact sorted JSON) — `StreamEvent.to_stream_fields` in `app_base/modules/events/infra/redis_streams.py`.
- The stream lives on this module's own Redis (`REDIS_URL`), trimmed to about `EVENTS_STREAM_MAXLEN` entries. A grep of the sibling repos found no reader of `diddicomms.events`.
- Example envelope: `docs/diddiconnect/fixtures/event-envelope.v1.json`.

### Other (tokens, JWKS, shared files, packages)
| What | Known consumers | Defined in |
|---|---|---|
| Audience `diddicomms` and scope names `diddicomms:backoffice:read`, `:backoffice:write`, `diddicomms:support-cases:read`, `:support-cases:write`, `diddicomms:messages:write` | `diddi-admin` (backoffice scopes); DiddiFreeID must register them (not verified) | constants at the top of `conversations/presentation/router.py`; `IDENTITY_AUDIENCE` in `core/settings.py` |
| Delegated-operator headers `X-Backoffice-Actor` (UUID), `X-Backoffice-Reason` (1-200 chars), `X-Request-ID` (`[A-Za-z0-9._-]{1,128}`, not only UUID since ticket 180) | `diddi-admin` (`backend/app/modules/diddicomms.py`) | `app_base/core/auth_deps.py`; fixture `docs/diddiconnect/fixtures/delegated-operator.v1.json` |
| Error body `{"error": {"code", "message", "request_id", "details"?}}` and the error codes | every HTTP consumer (which codes each one reads is not verified) | `app_base/core/errors.py`; fixture `docs/diddiconnect/fixtures/error-envelope.v1.json` |
| Module manifest `diddiconnect.module.v1` | not verified (no reader found in sibling code) | `manifests/diddicomms.v1.json`, schema `docs/diddiconnect/diddiconnect.module.v1.schema.json` |
| Peer manifests and the task-context standard | DiddiGo, DiddiSend, DiddiFood teams (documents; use not verified) | `docs/diddiconnect/manifests/*.connect.v1.json`, `docs/diddiconnect/DIDDICONNECT_INTEGRATION_STANDARD_V1.md`, `docs/CONTEXT_RESOLVER_CONTRACT.md` |
| Docs site (mkdocs, port 8041) | humans | `mkdocs.yml`, `Dockerfile.docs`, `docker-compose.docs.yml` |

DiddiComms publishes no JWKS, issues no tokens and ships no shared package.

## 2. Consumes (this module depends on others)

### Calls to other modules
| Module (repo) | What is called | Why | Client code (file) | Config / env var | If it is down |
|---|---|---|---|---|---|
| DiddiFreeID (`diddifree-auth`) | JWKS URL | Verify user and service JWTs (RS256) | `app_base/core/security.py` | `IDENTITY_JWKS_URL`, `IDENTITY_ISSUER`, `IDENTITY_AUDIENCE` | Not configured: `503 IDENTITY_JWKS_NOT_CONFIGURED`. Fetch failure: `401 TOKEN_INVALID` if PyJWT raises its own error type; exact behaviour not verified. |
| DiddiFreeID | `POST` to the service-token URL (client credentials; `POST /auth/service/token` per `diddifree-auth/INTEGRATIONS.md`) | Get S2S tokens for Go, Send, Support | `app_base/core/service_tokens.py` | `IDENTITY_SERVICE_TOKEN_URL`, `IDENTITY_HTTP_TIMEOUT_SECONDS` | `502 SERVICE_TOKEN_UNAVAILABLE` on the dependent call. |
| DiddiFreeID (`diddifree-auth`) | `GET /internal/v1/comms/users/{user_id}/phone` | The number to dial on a call attempt (ticket 555 / 572). Not cached | `app_base/modules/calls/infra/identity_phone.py` | `DIDDIFREEID_CLIENT_ID`, `DIDDIFREEID_CLIENT_SECRET`, `DIDDIFREEID_AUDIENCE`, `DIDDIFREEID_PHONE_SCOPE`, `DIDDIFREEID_BASE_URL` (empty = token URL host) | Calls only: `503 PHONE_DIRECTORY_UNAVAILABLE` / `_NOT_CONFIGURED`, `502 PHONE_DIRECTORY_AUTH_REJECTED`. No number = `422 CALL_TARGET_NUMBER_UNAVAILABLE`. Numbers are not guaranteed verified |
| DiddiGo (`diddi-go-backend`) | `GET /internal/v1/comms/tasks/{task_type}/{task_id}` | Who is on the ride, are chat and calls allowed (`phone_e164` is no longer used, ticket 555) | `app_base/modules/context/infra/resolver_client.py` | entry `diddigo` in `OWNER_SERVICE_RESOLVERS_JSON` (`base_url`, `client_id`, `client_secret`, `audience`, `scope`) | `503 CONTEXT_RESOLVER_UNAVAILABLE`; 401/403 from Go → `502 CONTEXT_RESOLVER_AUTH_REJECTED`; 404 → `404 CONTEXT_NOT_FOUND`. Task chat and calls stop. |
| DiddiSend (`diddi-send`) | `GET /internal/v1/comms/tasks/delivery/{delivery_id}` (contract `delivery-task-context.v1`) | Same, for deliveries | same file (`_parse_context_response`) | entry `diddisend` in `OWNER_SERVICE_RESOLVERS_JSON` | Same errors as DiddiGo. |
| DiddiFood (`diddifood-backend`) | same path shape (task type `food_order`) | Same, for food orders | same file | entry `diddifood` in `OWNER_SERVICE_RESOLVERS_JSON` | Route written (ticket 104). The human added the `diddifood` entry in Portainer on 2026-12-11; end to end use not verified. Same errors as DiddiGo. |
| DiddiShop (`diddi-shop`) | **Wanted, not possible yet**: `GET /internal/v1/comms/tasks/{task_type}/{task_id}` for shop orders | Same, for shop orders | same file (generic, no code needed) | entry `diddishop` in `OWNER_SERVICE_RESOLVERS_JSON` (not set) | `diddi-shop` has only `GET /internal/v1/comms/health` today, no task route, no scope. Opening a shop-order chat gives `503 CONTEXT_RESOLVER_NOT_CONFIGURED`. |
| DiddiSupport (`diddi-support`) | `POST /support/v1/internal/cases` | Create the support case | `app_base/modules/support/read_client.py` (`create_case`) | `DIDDISUPPORT_BASE_URL`, `DIDDISUPPORT_CLIENT_ID`, `DIDDISUPPORT_CLIENT_SECRET`, `DIDDISUPPORT_AUDIENCE`, `DIDDISUPPORT_CREATE_SCOPE` | `503 SUPPORT_UNAVAILABLE`. Support cannot be opened. |
| DiddiSupport | `POST /support/v1/internal/cases/{case_id}/messages` | Write a user message; write an AI message (`author_type: ai`, `author_id: service:diddicomms`) | same file (`send_user_message`, `send_ai_message`) | `DIDDISUPPORT_MESSAGES_SCOPE`, `DIDDISUPPORT_AI_MESSAGES_ENABLED` | `503 SUPPORT_UNAVAILABLE`. The user message is not stored locally either. |
| DiddiSupport | `GET /support/v1/internal/cases/{case_id}/messages` | List user-visible messages of a support conversation | same file (`list_user_visible_messages`) | `DIDDISUPPORT_SCOPE` | `503 SUPPORT_UNAVAILABLE`. Support history cannot be read. |
| DiddiSupport | `GET /support/v1/internal/cases/{case_id}/context` | Repair the local projection | same file (`get_case_context`), used by `scripts/reconcile_support_cases.py` | `DIDDISUPPORT_SCOPE` | Script fails; runtime not affected. |
| DiddiSupport | `GET /support/v1/internal/context/{origin_service}/{resource_type}/{resource_id}` | Business context | same file (`get_context`) | `DIDDISUPPORT_SCOPE` | No caller found in `app_base/` or `scripts/` (unused client method). |

DiddiFiles and DiddiPay are listed in the manifest as `proposed`. There is no client code for them.

### Events consumed
| Stream / topic | Event | From (repo) | Handler (file) |
|---|---|---|---|
| `diddisupport.events` (`SUPPORT_EVENTS_STREAM`), group `diddicomms` (`SUPPORT_EVENTS_CONSUMER_GROUP`) | `support.case.message.created[.v1]` | `diddi-support` (`src/diddi_support/infrastructure/outbox.py`) | `SupportEventHandler` in `app_base/modules/events/consumer.py`. Optional envelope keys `request_id`, `traceparent`, `tracestate` (ticket 201) are bound/continued while the event is projected (`app_base/core/observability/async_context.py`); absent or invalid = ignored. |
| same | `support.case.updated[.v1]`, `support.case.assigned[.v1]`, `support.case.resolved[.v1]` | `diddi-support` | same |
| `diddisend.events` (`DIDDISEND_EVENTS_STREAM`), group `diddicomms-delivery` (`DIDDISEND_EVENTS_CONSUMER_GROUP`) | `delivery.offer_created`, `delivery.status_changed`, `delivery.failed`, `delivery.retry_pending`, `delivery.payment_required` | `diddi-send` (`app/modules/delivery/infra/redis_outbox_publisher.py`) | `DiddiSendDeliveryEventHandler` in the same file |

- Both consumers run in the worker process (`app_base/modules/events/worker.py`), not in the API.
- Accepted entry shapes (`InboundEvent.from_stream_fields`): one field `event` holding a JSON envelope (what DiddiSupport sends), or flat fields (what DiddiSend sends). The event name is read from `event_type` or `name`. `event_id` must be a UUID.
- Other event types on these streams are acknowledged, marked processed and ignored. DiddiSupport publishes five types; four are handled and `support.case.created.v1` is ignored (same statement in `diddi-support/INTEGRATIONS.md`).
- Of the five DiddiSend names in the filter, only `delivery.failed` is in DiddiSend's `DeliveryEventName` enum (`diddi-send/INTEGRATIONS.md`, confirmed in `diddi-send/app/modules/delivery/domain/value_objects.py`). So in practice only `delivery.failed` is acted on; every other DiddiSend event is dropped silently.
- A support event for a case that has no local projection raises and ends in the DLQ after the retries.
- Dedupe table: `processed_events`, keyed by consumer group name + `event_id`.

### External services (not DiddiFree)
| Service | Used for | Config / env var |
|---|---|---|
| OpenRouter | Support AI: decision gate and reply text (`app_base/modules/ai/decision_gate.py`, `provider.py`). Off unless `AI_ENABLED=true`. | `AI_ENABLED`, `OPENROUTER_BASE_URL`, `OPENROUTER_API_KEY`, `OPENROUTER_PRIMARY_MODEL`, `OPENROUTER_FALLBACK_MODEL`, `OPENROUTER_REASONING_EFFORT`, `JEV_MODEL`, `JEV_TIMEOUT_SECONDS`, `DECISION_GATE_CONFIDENCE_THRESHOLD`, `DECISION_GATE_HISTORY_MESSAGES` |
| OTLP collector (DiddiObserve) | Traces for FastAPI, httpx, Redis, SQLAlchemy | `OTEL_EXPORTER_OTLP_ENDPOINT` |
| Redis of DiddiSupport | Source of `diddisupport.events` | `SUPPORT_EVENTS_REDIS_URL` (Portainer default points to `host.docker.internal:16382`) |
| Redis of DiddiSend | Source of `diddisend.events` | `DIDDISEND_EVENTS_REDIS_URL` (same default) |
| Phone dialer on the user's device | The call itself: the API only returns `tel:<number>` | none |

## 3. Auth between modules
**How DiddiComms proves who it is.** It asks DiddiFreeID for a client-credentials token: `POST IDENTITY_SERVICE_TOKEN_URL`, form fields `grant_type`, `client_id`, `client_secret`, `audience`, `scope`, header `X-Client-ID`. It then sends `Authorization: Bearer <token>`, `X-Client-ID` and `X-Request-ID` (the resolver also sends `X-Correlation-ID`). Since ticket 180 every outgoing httpx call (including OpenRouter, D9) gets `X-Request-ID` from `app_base/core/observability/http_client.py`, and `traceparent` when tracing is on. Incoming `X-Request-ID` is validated, `X-Correlation-ID` is an alias only when it is absent; responses and crash 500s carry `X-Request-ID`. Tokens are cached in memory per scope until about 30 s before expiry (`app_base/core/service_tokens.py`).

| Target | Audience | Scope requested | Where the client id and secret come from |
|---|---|---|---|
| DiddiGo | `diddigo` | `diddigo:comms-task:read` | `OWNER_SERVICE_RESOLVERS_JSON` (per owner service) |
| DiddiSend | `diddisend` | decided 2026-12-11: `diddisend:comms-task:read` (docs branch 460). DiddiSend still checks `diddisend:comms:delivery-context:read` until it changes | `OWNER_SERVICE_RESOLVERS_JSON` |
| DiddiFood | `diddifood` | per the `diddifood` entry (values not read) | `OWNER_SERVICE_RESOLVERS_JSON` |
| DiddiFreeID | `diddifree-id` | `identity:comms-phone:read` | `DIDDIFREEID_CLIENT_ID`, `DIDDIFREEID_CLIENT_SECRET` |
| DiddiSupport | `DIDDISUPPORT_AUDIENCE` (default `diddi-support`) | `DIDDISUPPORT_SCOPE`, `DIDDISUPPORT_CREATE_SCOPE`, `DIDDISUPPORT_MESSAGES_SCOPE` (one token per scope) | `DIDDISUPPORT_CLIENT_ID`, `DIDDISUPPORT_CLIENT_SECRET` |

Audiences and scopes for Go and Send are whatever the JSON says; the values above come from `manifests/diddicomms.v1.json`. Both providers expect the subject `service:diddicomms` (seen in `diddi-go-backend/INTEGRATIONS.md` and `diddi-support/src/diddi_support/presentation/internal_router.py`).

**How DiddiComms checks callers** (`app_base/core/security.py`, `app_base/core/auth_deps.py`).
- Users: `Authorization: Bearer`. RS256 through JWKS, issuer `IDENTITY_ISSUER`, claims `sub`, `exp`, `iat` required, `status` must be `active`, `sub` must be a UUID. Audience is not checked (DiddiFreeID user tokens carry no `aud`, per `diddifree-auth/INTEGRATIONS.md`). Service tokens are refused (`403 USER_TOKEN_REQUIRED`).
- Services: same signature check plus audience `IDENTITY_AUDIENCE` (`diddicomms`), `token_type` = `service`, `sub` starts with `service:`, header `X-Client-ID` equal to the `client_id` claim, required scope present in the space-separated `scope` claim.
- Backoffice: all of the above with subject exactly `service:diddiadmin`, plus `X-Backoffice-Actor`, `X-Backoffice-Reason`, `X-Request-ID`. Write routes also need `Idempotency-Key`.
- Metrics: bearer equal to `METRICS_BEARER_TOKEN`. Startup fails in `production` if the local default is still set.
- OpenRouter: bearer `OPENROUTER_API_KEY`.

## 4. If you change X, tell Y
| If you change... | These repos must know | How they are affected |
|---|---|---|
| Any user route path, request/response field, or status value under `/comms/v1/tasks`, `/conversations`, `/support/conversations`, `/support/categories` | `diddifree-frontend`, `tests` | Chat, call and support screens break. Response models use `extra="forbid"` on our side; client parsing strictness not verified. |
| WebSocket URL, auth, subprotocol names, event types, payload keys or close codes | `diddifree-frontend` | Live chat stops or reconnect loops. |
| Error body shape or error codes | `diddifree-frontend`, `diddi-admin` | Error handling keyed on `code`. |
| `/comms/v1/backoffice/*` routes, operator headers, scopes `diddicomms:backoffice:*`, expected subject `service:diddiadmin` | `diddi-admin` | Backoffice conversation, message and call actions fail. |
| Audience `diddicomms`, scope names, or the service-token checks | `diddifree-auth` (client registration) and `diddi-admin` | Callers get 401/403. |
| What we send to `/internal/v1/comms/tasks/...` or how we parse the answer (`CommunicationContext`, `delivery-task-context.*`) | `diddi-go-backend`, `diddi-send` (and `diddifood-backend` when it adds the route) | Chat and call authorisation for their tasks. |
| Scopes or audiences we request (`diddigo:comms-task:read`, `diddisend:comms:delivery-context:read`, `diddi-support:*`) | `diddifree-auth` and the target module | Token requests or the target's scope check fail. |
| Calls to `/support/v1/internal/*` (payloads, idempotency keys, AI author fields) | `diddi-support` | Cases or messages rejected or duplicated. |
| Consumer group names, accepted event names or envelope parsing for `diddisupport.events` / `diddisend.events` | `diddi-support`, `diddi-send` | Their events are ignored or sent to our DLQ. |
| Stream name `diddicomms.events`, entry fields or event names | no external consumer found; tell the PM before assuming it is safe | The repo's own WebSocket depends on it. |
| `/health`, `/ready`, `/internal/metrics`, metric names | `diddi-observe`, `tests` | Probes, scraping, dashboards. |
| `manifests/diddicomms.v1.json` or `docs/diddiconnect/*` | peer teams reading the DiddiConnect standard (PM to relay) | Declared contract changes. |
| Env var names in `docker-compose.portainer.yml` | whoever runs the Portainer stack (human) | Variables silently ignored at deploy. |

## 5. Open questions
- **Calls on DiddiSend deliveries.** Numbers now come from DiddiFreeID (ticket 555), so Send's `phone_numbers: "redacted"` no longer blocks them. Not tested on staging.
- **Manifest says DiddiSupport does not publish its stream yet; DiddiSupport code does.** `diddi-support` has an outbox publisher to `diddisupport.events` with the `event` field our consumer reads. Whether it runs on staging, and whether both sides share one Redis, is not verified.
- **`support.case.resolved.v1`**: `diddi-support/INTEGRATIONS.md` lists it as published; the emitting line was not found in our own quick read of its code. Our handler also closes the conversation when an update carries `status: resolved`.
- **DiddiSend event names do not match (confirmed on both sides).** Our filter has `delivery.offer_created`, `delivery.status_changed`, `delivery.failed`, `delivery.retry_pending`, `delivery.payment_required`. DiddiSend only publishes `delivery.failed` from that list; the other four are WebSocket or log names there. Its real events (`delivery.created`, `delivery.assigned`, `delivery.delivered`, `delivery.cancelled`, ...) are ignored here. Someone must decide which side changes.
- **DiddiSend context route is off by default** (`DIDDISEND_COMMS_CONTEXT_ENABLED`, per `diddi-send/INTEGRATIONS.md`). Whether delivery chat works on staging is not verified.
- **Support case creation depends on DiddiSupport allow-lists** (`CASE_DELEGATED_ORIGIN_SERVICES`, `CONTEXT_READER_ALLOWED_SERVICES`, `DIDDICOMMS_SERVICE_CLIENT_ID`, per `diddi-support/INTEGRATIONS.md`). Their deployed values are not verified.
- **Food naming.** Our category catalog uses task type `food_order` for `diddifood`; `diddifood-backend/INTEGRATIONS.md` says Food serves resource type `order`. Not aligned yet.
- **No reader of `diddicomms.events` outside this repo**, and nothing consumes `comms.delivery.event.received.v1`. The DiddiSend consumer currently only produces audit rows.
- **DiddiSend scope.** Human decision 2026-12-11: use `diddisend:comms-task:read`. Not working until DiddiFreeID registers it and DiddiSend accepts it (tickets 463, 465). The deployed `OWNER_SERVICE_RESOLVERS_JSON` was not read.
- **DiddiFood**: route exists in `diddifood-backend` (ticket 104) and the human added the `diddifood` entry on 2026-12-11. Not verified end to end.
- **DiddiShop** (human request 2026-12-12): shop must become an owner module like Go, Send and Food. Missing: a task route in `diddi-shop`, a task type name for shop orders (the support catalog `order_issue` only lists `diddifood`/`food_order`), a DiddiFreeID client and scope, then the `diddishop` entry. No comms code is needed for the resolver itself.
- **Phone numbers (ticket 555).** Code reads DiddiFreeID; not verified on staging. DiddiGo may drop `participants[].phone_e164` (their ticket 556) only after that check.
- **DiddiFreeID registration** of the `diddicomms` clients, audience and scopes: `diddifree-auth/INTEGRATIONS.md` lists this repo as a token caller and JWKS reader, but the registered clients and scopes are data, not code. Not verified.
- **Consumers of `GET /comms/v1/support/cases*`** (scope `diddicomms:support-cases:read`): none found in sibling application code.
- **AI message contract.** DiddiSupport's internal router has a branch for `author_type` AI with `author_id == "service:diddicomms"`, but our flag `DIDDISUPPORT_AI_MESSAGES_ENABLED` defaults to `false`. End-to-end behaviour not verified.
- **DiddiObserve.** `diddi-observe/INTEGRATIONS.md` says there is no OTLP route for DiddiComms: traces sent to `OTEL_EXPORTER_OTLP_ENDPOINT` would get 404. It also flags that metrics are scraped over plain HTTP on a public IP. Live scraping is not verified.
- **DiddiAdmin has no manifest entry for DiddiComms**; its calls are hard-coded in `DiddiCommsAdapter` (`diddi-admin/INTEGRATIONS.md`). Its four calls match our backoffice routes.
- Cross-check with sibling `INTEGRATIONS.md` files (`diddi-go-backend`, `diddi-send`, `diddi-support`, `diddi-admin`, `diddifree-frontend`, `diddifree-auth`, `diddi-observe`, `diddifood-backend`): routes, scopes and consumers agree with this file, except the points listed above. `diddi-review-worker` and `diddi-rewards` do not use DiddiComms.
- Not read in full: `docs/integrations/*.md`, `docs/OPERATIONS_RUNBOOK.md`, `docs/PORTAINER_ENV_AND_DIDDIGO.md`, `scripts/`, `app_base/core/rate_limit.py`, `app_base/core/metrics.py`. `.env` files were not opened.
