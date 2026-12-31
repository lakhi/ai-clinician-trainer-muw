#!/usr/bin/env bash
# Starts the app on this computer: http://localhost:8000
#
#   ./dev.sh          with the voice models on Azure (needs `az login`)
#   ./dev.sh fake     without Azure: a soft tone answers instead of the patient
#
# The Azure key is read when the app starts and only kept in memory. PATIENT_FILE says who the voice model plays.
set -euo pipefail
cd "$(dirname "$0")"

GROUP="${AZURE_GROUP:-g-ai-clinician-trainer-muw}"
ACCOUNT="${AZURE_ACCOUNT:-oai-ai-clinician-trainer-muw}"
PRIVATE_PATIENT="../private/persona/patient.md"

export TEST_PAGE=1
if [[ "${1:-}" != fake ]]; then
  [[ -z "${PATIENT_FILE:-}" && -f "$PRIVATE_PATIENT" ]] && export PATIENT_FILE="$PRIVATE_PATIENT"
  export AZURE_OPENAI_ENDPOINT="https://$ACCOUNT.openai.azure.com"
  AZURE_OPENAI_KEY="$(az cognitiveservices account keys list --resource-group "$GROUP" --name "$ACCOUNT" --query key1 --output tsv)"
  export AZURE_OPENAI_KEY
fi
echo "Patient: ${PATIENT_FILE:-the sample patient}"
exec uv run uvicorn main:app --host 127.0.0.1 --port "${PORT:-8000}"
