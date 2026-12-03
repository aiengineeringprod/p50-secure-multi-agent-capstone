# Azure deployment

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
  chat model supporting tool/structured output, temperature and max_tokens.
- Rights to deploy Container Apps and create role assignments. The service uses
  managed identity for inference; database credentials stay in Container Apps
  secrets. Private networking, database provisioning/backups and subscription
  policy are operator-owned prerequisites, not silently created tutorial defaults.

## Build, inspect and deploy

Run from the P01 project directory. Set `RG`, `ACR` and immutable `TAG` values.

```sh
az login
az acr build --registry "$ACR" --image "p01-api:$TAG" --file backend/Dockerfile backend
az acr build --registry "$ACR" --image "p01-ui:$TAG" --file frontend/Dockerfile frontend
az bicep build --file deploy/azure/main.bicep
```

Provide a permission-restricted parameter JSON **outside source control** with
`managedEnvironmentId`, `registryName`, `apiImage`, `uiImage`, `databaseUrl`,
`authKeys`, `openAiAccountName` and `openAiDeployment`. Use a database URL like
`postgresql+asyncpg://USER:URL_ENCODED_PASSWORD@HOST:5432/DB?ssl=require`.
`authKeys` is a JSON string mapping a random 32+ character key to a principal,
for example `{"tenant_id":"learning-lab","caller_id":"cloud-engineer","role":"operator"}`.
Never use an example string as the actual key.

```sh
az deployment group what-if --resource-group "$RG" \
  --template-file deploy/azure/main.bicep --parameters @/secure/p01.parameters.json
az deployment group create --resource-group "$RG" \
  --template-file deploy/azure/main.bicep --parameters @/secure/p01.parameters.json
```

Connect through the output UI URL and verify `/health/ready`, the authenticated
session provider (`azure`), one bounded task and its token usage. RBAC can take
time to propagate; a rejected call is a dependency failure, never a fixture run.
Use Azure Monitor/OTLP ingestion for retained traces; the local Jaeger instance
is not deployed by this template.

## Single-executor deployment constraint

The advisory lock deliberately prevents overlapping executors. Do not autoscale
the API, enable multiple workers, or assume zero-downtime rolling upgrades.
For an update, stop/deactivate the old API revision and confirm termination before
deploying its replacement, accepting downtime. Review unknown-outcome tasks
after a restart. P30/P43 cover distributed execution and more advanced deployment.

Set Azure OpenAI quota and cost alerts independently. The application's token
guard is not an Azure spend cap. No embeddings deployment is needed for P01;
later retrieval PRDs introduce Azure embedding models and ingestion.
