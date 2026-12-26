// Azure OpenAI account with one realtime voice deployment.
//
// Deploy with:
//   az deployment group create --resource-group <group> --template-file infra/openai.bicep

@description('Name of the Azure OpenAI account. Also used as its subdomain, so it must be globally unique.')
param accountName string = 'oai-ai-clinician-trainer-muw'

@description('Set explicitly, because the resource group may be in a region without realtime models.')
@allowed([
  'swedencentral'
  'francecentral'
])
param location string = 'swedencentral'

@description('Deployment capacity in quota units.')
param realtimeCapacity int = 10

var modelName = 'gpt-realtime-2.1'
var modelVersion = '2026-07-07'

// Self-harm blocks high severity only, because the simulated patient has to be
// able to talk about suicidal thoughts. Everything else keeps Azure's defaults.
var severityFilters = [
  { name: 'Selfharm', threshold: 'High' }
  { name: 'Hate', threshold: 'Medium' }
  { name: 'Sexual', threshold: 'Medium' }
  { name: 'Violence', threshold: 'Medium' }
]

var promptFilters = [for f in severityFilters: {
  name: f.name
  source: 'Prompt'
  severityThreshold: f.threshold
  blocking: true
  enabled: true
}]

var completionFilters = [for f in severityFilters: {
  name: f.name
  source: 'Completion'
  severityThreshold: f.threshold
  blocking: true
  enabled: true
}]

var otherFilters = [
  { name: 'Jailbreak', source: 'Prompt', blocking: true, enabled: true }
  { name: 'Protected Material Text', source: 'Completion', blocking: true, enabled: true }
  { name: 'Protected Material Code', source: 'Completion', blocking: false, enabled: true }
]

resource account 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: accountName
  location: location
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  tags: resourceGroup().tags
  properties: {
    customSubDomainName: accountName
    publicNetworkAccess: 'Enabled'
  }
}

resource filterPolicy 'Microsoft.CognitiveServices/accounts/raiPolicies@2024-10-01' = {
  parent: account
  name: 'selfharm-high-only'
  properties: {
    mode: 'Blocking'
    basePolicyName: 'Microsoft.DefaultV2'
    contentFilters: concat(promptFilters, completionFilters, otherFilters)
  }
}

resource realtime 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: account
  name: modelName
  sku: {
    // Data Zone keeps processing inside the EU. Never use a Global SKU here.
    name: 'DataZoneStandard'
    capacity: realtimeCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: modelName
      version: modelVersion
    }
    raiPolicyName: filterPolicy.name
    // The patient must not change during a study, so upgrades are manual.
    versionUpgradeOption: 'NoAutoUpgrade'
  }
}

output endpoint string = account.properties.endpoint
output deploymentName string = realtime.name
