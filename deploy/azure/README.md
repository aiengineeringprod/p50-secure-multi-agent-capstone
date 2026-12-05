# P50 Azure deployment

This template deploys the two application images to an **existing secured Azure
Container Apps environment** and grants its user-assigned identity AcrPull and
Cognitive Services OpenAI User. It does not create paid infrastructure during
local startup. Actual deployment requires subscription authorization and is not
part of the local test evidence.

## Prerequisites

- Azure CLI with Bicep; a resource group and a VNet-integrated Container Apps
  environment with private connectivity to PostgreSQL.
- An Azure Container Registry in that resource group.
- Azure Database for PostgreSQL Flexible Server (PostgreSQL 16), a dedicated
  application database/user, and `vector` enabled in allowed extensions.
  Run `CREATE EXTENSION IF NOT EXISTS vector;` as an authorized owner.
- An existing Azure OpenAI account in the same resource group and a deployed
  chat deployment supporting JSON-object responses and temperature, plus a
  text-embedding-3 deployment supporting `dimensions=256`. The database schema
  stores `vector(256)`; default 1,536-dimensional embeddings are not compatible.
- Rights to deploy Container Apps and create role assignments. The service uses
  managed identity for inference; database credentials stay in Container Apps
  secrets. Private networking, database provisioning/backups and subscription
  policy are operator-owned prerequisites, not silently created tutorial defaults.

## Build, inspect and deploy

Run from the P50 project directory. Set `RG`, `ACR` and immutable `TAG` values.

```sh
az login
az acr build --registry "$ACR" --image "p50-api:$TAG" --file backend/Dockerfile .
az acr build --registry "$ACR" --image "p50-ui:$TAG" --file frontend/Dockerfile frontend
az bicep build --file deploy/azure/main.bicep
```

Provide a permission-restricted parameter JSON **outside source control** with
`managedEnvironmentId`, `registryName`, `apiImage`, `uiImage`, `databaseUrl`,
`schemaDatabaseUrl`, `appDbPassword`, `authKeys`, `openAiAccountName`,
`openAiChatDeployment` and `openAiEmbeddingDeployment`.

The default resource prefix is `p50-capstone`, not P01's prefix. Use distinct
prefixes when deploying multiple lab instances into one resource group.

- `databaseUrl`: `postgresql+asyncpg://p50_app:URL_ENCODED_PASSWORD@HOST:5432/DB?ssl=require`.
- `schemaDatabaseUrl`: a separate schema owner's TLS connection URL.
- `appDbPassword`: the same password encoded in `databaseUrl`, supplied unencoded.

The schema owner must be authorized to create the extension, schema and application
role. Startup DDL runs using only `SCHEMA_DATABASE_URL`; application queries use
the RLS-bound `p50_app` credential. These three values are Container Apps secrets,
not plain environment values. Database credentials are not yet managed-identity
credentials and require operator rotation.
`authKeys` is a JSON string mapping a random 32+ character key to a principal,
for example `{"tenant_id":"learning-lab","caller_id":"cloud-engineer","role":"operator"}`.
Provision a separate `approver` credential for human approvals; never reuse the
requester's identity. Never use an example string as the actual key.

```sh
az deployment group what-if --resource-group "$RG" \
  --template-file deploy/azure/main.bicep --parameters @/secure/p50.parameters.json
az deployment group create --resource-group "$RG" \
  --template-file deploy/azure/main.bicep --parameters @/secure/p50.parameters.json
```

Connect through the output UI URL and verify `/health/ready`, the authenticated
session provider (`azure`), one bounded task and its token usage. RBAC can take
time to propagate; a rejected call is a dependency failure, never a fixture run.
The adapter uses `DefaultAzureCredential` when no local API key is configured.
`AZURE_CLIENT_ID` selects the template's user-assigned managed identity for both
chat and embeddings. Authentication failures are explicit dependency failures;
there is no fixture fallback. Fixture fault injection and retrieved-instruction
trust are disabled by the cloud template.

## Single-executor deployment constraint

The template keeps one API replica. P50 does not implement a distributed execution
lease or guarantee exactly-once execution across replicas; do not treat this
configuration as an HA deployment. Plan controlled upgrades and review interrupted
or ambiguous runs. Persisted in-app trace records are available, but this template
does not deploy an external OpenTelemetry collector.

Set Azure OpenAI quota and cost alerts independently. The application's token
guard is not an Azure spend cap. P50 ingests its fixture corpus using the configured
embedding provider on startup, so a real Azure startup incurs embedding requests.
Do not deploy until the subscription owner authorizes that spend.

## Verification boundary

Provider contract tests use mocked HTTP and Azure credentials. Template compilation
and environment-parity checks are not a live deployment, RBAC propagation check,
database provisioning test or paid inference test. Current results are recorded in
`docs/verification.md` and the portfolio registry; do not infer Azure readiness from
the presence of this template.
