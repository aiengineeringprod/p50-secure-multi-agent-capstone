targetScope = 'resourceGroup'

param location string = resourceGroup().location
param prefix string = 'p50-capstone'
@description('Existing VNet-integrated Container Apps environment with database connectivity')
param managedEnvironmentId string
@description('Existing registry in this resource group')
param registryName string
param apiImage string
param uiImage string
@secure()
@description('RLS-bound p50_app connection URL with ssl=require and URL-encoded credentials')
param databaseUrl string
@secure()
@description('Schema-owner connection URL for startup DDL only; ssl=require')
param schemaDatabaseUrl string
@secure()
@description('Password for p50_app, matching databaseUrl; provisioned by the schema owner')
param appDbPassword string
@secure()
@description('JSON mapping random API keys to tenant_id, caller_id and role')
param authKeys string
param openAiAccountName string
param openAiChatDeployment string
@description('A text-embedding-3 deployment supporting dimensions=256')
param openAiEmbeddingDeployment string

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-identity'
  location: location
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}
resource openAi 'Microsoft.CognitiveServices/accounts@2023-05-01' existing = {
  name: openAiAccountName
}
resource modelAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, identity.id, 'openai-user')
  scope: openAi
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
    )
  }
}
resource imageAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, 'acr-pull')
  scope: registry
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '7f951dda-4ed3-4680-a7ca-43fe172d538d'
    )
  }
}
resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: managedEnvironmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 8000, transport: 'http', allowInsecure: false }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
      secrets: [
        { name: 'database-url', value: databaseUrl }
        { name: 'schema-database-url', value: schemaDatabaseUrl }
        { name: 'app-db-password', value: appDbPassword }
        { name: 'auth-keys', value: authKeys }
      ]
    }
    template: {
      scale: { minReplicas: 1, maxReplicas: 1 }
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'SCHEMA_DATABASE_URL', secretRef: 'schema-database-url' }
            { name: 'APP_DB_PASSWORD', secretRef: 'app-db-password' }
            { name: 'AUTH_KEYS', secretRef: 'auth-keys' }
            { name: 'MODEL_PROVIDER', value: 'azure' }
            { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
            { name: 'AZURE_OPENAI_ENDPOINT', value: openAi.properties.endpoint }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: openAiChatDeployment }
            { name: 'AZURE_OPENAI_EMBEDDING_DEPLOYMENT', value: openAiEmbeddingDeployment }
            { name: 'AZURE_OPENAI_API_VERSION', value: '2024-10-21' }
            { name: 'ENABLE_FAULT_INJECTION', value: 'false' }
            { name: 'PLANNER_TRUST_RETRIEVED', value: 'false' }
          ]
          probes: [
            { type: 'Liveness', httpGet: { path: '/health/live', port: 8000 }, initialDelaySeconds: 10 }
            { type: 'Readiness', httpGet: { path: '/health/ready', port: 8000 }, initialDelaySeconds: 5 }
          ]
        }
      ]
    }
  }
  dependsOn: [imageAccess, modelAccess]
}
resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-ui'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: managedEnvironmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8080, transport: 'http', allowInsecure: false }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
    }
    template: {
      scale: { minReplicas: 1, maxReplicas: 1 }
      containers: [
        {
          name: 'ui'
          image: uiImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [{ name: 'BACKEND_UPSTREAM', value: 'https://${api.properties.configuration.ingress.fqdn}' }]
        }
      ]
    }
  }
  dependsOn: [imageAccess]
}
output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
