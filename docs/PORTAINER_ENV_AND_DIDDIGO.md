# Portainer Environment And DiddiGo Wiring

## Portainer Stack

Stack:

- Name: `diddi-comms`
- Environment: `diddifree-prod`
- Repository: `https://github.com/diddifreecmr-droid/diddi-comms.git`
- Reference: `refs/heads/main`
- Compose path: `docker-compose.portainer.yml`
- Public API: `https://messaging.diddifree.com`

Configured environment keys:

- `ENVIRONMENT=staging`
- `LOG_LEVEL=INFO`
- `DIDDICOMMS_POSTGRES_DB`
- `DIDDICOMMS_POSTGRES_USER`
- `DIDDICOMMS_POSTGRES_PASSWORD`
- `DIDDICOMMS_API_PORT=8040`
- `DIDDICOMMS_DOCS_PORT=8041`
- `IDENTITY_ISSUER=diddifree-id`
- `IDENTITY_JWKS_URL=https://auth-staging.diddifree.com/identity/v1/.well-known/jwks.json`
- `IDENTITY_SERVICE_TOKEN_URL=https://auth-staging.diddifree.com/identity/v1/auth/service/token`
- `METRICS_BEARER_TOKEN`
- `OWNER_SERVICE_RESOLVERS_JSON`
- `OTEL_EXPORTER_OTLP_ENDPOINT`

Do not commit secret values. Keep the database password, metrics token, and
owner resolver client secrets only in Portainer or a later secret manager.

## Documentation Service

The same stack contains an independent `docs` service built from
`Dockerfile.docs`. It publishes MkDocs Material through the host port configured
by `DIDDICOMMS_DOCS_PORT`:

```text
http://<SERVER_IP>:8041
```

The service does not require PostgreSQL, Redis, FreeID, or inter-container
network access. The port is intentionally exposed on the server IP so frontend,
Support, and module teams can consult the same versioned contracts. Restrict
network access with the host firewall or the infrastructure access policy.

Deployment and validation details are in `docs/MKDOCS_DOCKER.md`.
The repository also provides `docker-compose.docs.yml` when operations prefer
an independent Portainer stack named `diddicomms-docs`.

## DiddiGo Resolver Entry

`OWNER_SERVICE_RESOLVERS_JSON` contains a `diddigo` entry with this shape:

```json
{
  "diddigo": {
    "base_url": "https://go-staging.diddifree.com",
    "client_id": "diddicomms-staging-diddigo",
    "client_secret": "<stored only in Portainer>",
    "audience": "diddigo",
    "scope": "diddigo:comms-task:read"
  }
}
```

The matching DiddiFreeID service client must be active:

- Client ID: `diddicomms-staging-diddigo`
- Service: `diddicomms`
- Environment: `staging`
- Allowed audience: `diddigo`
- Allowed scope: `diddigo:comms-task:read`

## DiddiSend Resolver Entry

Without this entry, opening a delivery chat or a delivery support case answers
`503 CONTEXT_RESOLVER_NOT_CONFIGURED` (ticket 460). Add it next to `diddigo`:

```json
{
  "diddisend": {
    "base_url": "https://diddisend-api-staging.diddifree.com",
    "client_id": "diddicomms-staging-diddisend",
    "client_secret": "<stored only in Portainer>",
    "audience": "diddisend",
    "scope": "diddisend:comms-task:read"
  }
}
```

The scope name follows the DiddiConnect standard (`<module>:comms-task:read`, human
decision 2026-12-11). **DiddiSend currently checks `diddisend:comms:delivery-context:read`**
(its `diddisend_comms_context_scope`): until DiddiSend accepts `comms-task:read`, the call
is refused. This is the open point of ticket 460.

The matching DiddiFreeID service client (service `diddicomms`, audience `diddisend`,
scope `diddisend:comms-task:read`) must be active before the entry is used. The base URL is in
`coord/STAGING_URLS.md`.

## DiddiFood Resolver Entry

Add a `diddifood` entry next to `diddigo` in `OWNER_SERVICE_RESOLVERS_JSON`
(no code change: the resolver is generic):

```json
{
  "diddifood": {
    "base_url": "https://diddifood-backend-staging.diddifree.com",
    "client_id": "diddicomms-staging-diddifood",
    "client_secret": "<stored only in Portainer>",
    "audience": "diddifood",
    "scope": "diddifood:comms-task:read"
  }
}
```

The matching DiddiFreeID service client (scope requested in ticket 105) must be
active before the entry is used. Food serves `GET
/internal/v1/comms/tasks/food_order/{order_id}`; see
`docs/integrations/diddifood.md` for roles and state policies.

## DiddiGo Service Changes

DiddiGo must expose this internal resolver endpoint:

```http
GET /internal/v1/comms/tasks/{task_type}/{task_id}
Authorization: Bearer <service-token>
X-Client-ID: diddicomms-staging-diddigo
```

For the first slice:

- `task_type=ride`
- `task_id=<ride uuid>`
- Required audience: `diddigo`
- Required scope: `diddigo:comms-task:read`
- Expected subject: `service:diddicomms`

The endpoint returns the communication context for the ride: task reference,
state, version, participants by `user_id`, channel permissions, and optional
`closes_at`. DiddiComms stores the conversation against
`owner_service + task_type + task_id`, not against a DiddiGo-specific table.

Current integration signal:

- DiddiComms can obtain a service token for DiddiGo.
- `https://go-staging.diddifree.com/internal/v1/comms/tasks/ride/<uuid>`
  currently returns `404`, which means the DiddiGo resolver route still needs
  to be deployed on the DiddiGo staging backend.

## Smoke Checks

After Portainer redeploy:

```bash
curl https://messaging.diddifree.com/health
curl https://messaging.diddifree.com/ready
curl https://messaging.diddifree.com/comms/v1/ping
curl http://<SERVER_IP>:8041/
curl -H "Authorization: Bearer $METRICS_BEARER_TOKEN" \
  https://messaging.diddifree.com/internal/metrics
```

After DiddiGo route deployment:

```bash
curl -H "Authorization: Bearer $DIDDICOMMS_TO_DIDDIGO_TOKEN" \
  -H "X-Client-ID: diddicomms-staging-diddigo" \
  https://go-staging.diddifree.com/internal/v1/comms/tasks/ride/<ride-id>
```
