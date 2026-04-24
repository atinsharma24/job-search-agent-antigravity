#!/bin/bash

set -euo pipefail

# shellcheck source=/dev/null
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/load_env.sh"
load_vault_env

VAULT_PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCOUT_MODEL="${SCOUT_MODEL:-gemini-3.1-flash-lite-preview}"
APPLY_THRESHOLD="${APPLY_THRESHOLD:-0.70}"
MANUAL_APPROVAL="${MANUAL_APPROVAL:-0}"
APPLY_MACRO_PATH="$VAULT_PATH/scripts/browseros_apply_macro.sh"
PAYLOAD_EXTRACTOR="$VAULT_PATH/scripts/extract_llm_apply_payload.py"
DISCOVERY_FEEDER="$VAULT_PATH/scripts/job_discovery_feeder.py"
NOTIFY_SCRIPT="$VAULT_PATH/scripts/notify_user.sh"
APPROVAL_FILE="$VAULT_PATH/active_application_context/manual_approval.approved"
DRY_RUN_FLAG=""
DISCOVERY_ARGS=()
MACRO_ARGS=()

is_enabled() {
  [[ "${1:-}" =~ ^(1|true|TRUE|yes|YES|on|ON)$ ]]
}

if is_enabled "${DRY_RUN:-}"; then
  DRY_RUN_FLAG="--dry-run"
  DISCOVERY_ARGS+=("$DRY_RUN_FLAG")
  MACRO_ARGS+=("$DRY_RUN_FLAG")
fi

mkdir -p "$VAULT_PATH/logs/run_reports"
find "$VAULT_PATH/logs/run_reports" -type f -mtime +30 -delete
LOG_FILE="$VAULT_PATH/logs/run_reports/$(date +%Y-%m-%d_%H-%M-%S).log"

cd "$VAULT_PATH" || exit

echo "--- [1/2] Discovery Run Started: $(date) ---" >> "$LOG_FILE"

RAW_OUTPUT_FILE="$(mktemp)"
PAYLOAD_FILE="$(mktemp)"
DISCOVERY_FILE="$(mktemp)"

cleanup() {
  rm -f "$RAW_OUTPUT_FILE" "$PAYLOAD_FILE" "$DISCOVERY_FILE"
}

trap cleanup EXIT

if ! python3 "$DISCOVERY_FEEDER" --output-file "$DISCOVERY_FILE" "${DISCOVERY_ARGS[@]}" >> "$LOG_FILE" 2>&1; then
  echo "--- Discovery Failed: $(date) ---" >> "$LOG_FILE"
  exit 1
fi

DISCOVERY_PACKET="$(cat "$DISCOVERY_FILE")"

if [[ "$DISCOVERY_PACKET" == "[]" || -z "$DISCOVERY_PACKET" ]]; then
  echo "No new jobs discovered. Exiting cleanly." >> "$LOG_FILE"
  echo "--- Run Finished: $(date) ---" >> "$LOG_FILE"
  exit 0
fi

read -r -d '' SCOUT_PROMPT <<EOF || true
@job-scout Use this pre-extracted discovery packet as the only active input:
$DISCOVERY_PACKET

Execute prompt #01 from $VAULT_PATH/prompts/job-automation-library/01_scout_and_filter.md.
Do not perform portal discovery in this step. Evaluate only the supplied packet and return one flat JSON object.
Use APPLY_THRESHOLD=${APPLY_THRESHOLD} as the minimum stack-alignment threshold for action="apply".
EOF

echo "--- [2/2] Fast-Path Scout Run Started: $(date) ---" >> "$LOG_FILE"

if ! gemini-cli --model "$SCOUT_MODEL" "$SCOUT_PROMPT" > "$RAW_OUTPUT_FILE" 2>&1; then
  cat "$RAW_OUTPUT_FILE" >> "$LOG_FILE"
  echo "--- Run Failed: $(date) ---" >> "$LOG_FILE"
  exit 1
fi

cat "$RAW_OUTPUT_FILE" >> "$LOG_FILE"
if ! python3 "$PAYLOAD_EXTRACTOR" \
  --source-file "$RAW_OUTPUT_FILE" \
  --output-file "$PAYLOAD_FILE" >> "$LOG_FILE" 2>&1; then
  echo "No JSON payload found in scout output." >> "$LOG_FILE"
  echo "--- Run Failed: $(date) ---" >> "$LOG_FILE"
  exit 1
fi

ACTION="$(python3 "$PAYLOAD_EXTRACTOR" --payload-file "$PAYLOAD_FILE" --field action)"
COMPANY="$(python3 "$PAYLOAD_EXTRACTOR" --payload-file "$PAYLOAD_FILE" --field company)"
ROLE="$(python3 "$PAYLOAD_EXTRACTOR" --payload-file "$PAYLOAD_FILE" --field job_title)"

wait_for_manual_approval() {
  local started_at current_time approved_marker
  started_at="$(date +%s)"
  approved_marker="$VAULT_PATH/active_application_context/manual_approval.approved.$started_at.used"

  echo "Manual approval requested. Waiting up to 300 seconds for $APPROVAL_FILE." >> "$LOG_FILE"
  if [[ -x "$NOTIFY_SCRIPT" ]]; then
    "$NOTIFY_SCRIPT" "$ROLE" "$COMPANY" "approval_requested" >> "$LOG_FILE" 2>&1 || true
  fi

  while true; do
    if [[ -f "$APPROVAL_FILE" ]]; then
      mv "$APPROVAL_FILE" "$approved_marker"
      echo "Manual approval received via $approved_marker." >> "$LOG_FILE"
      return 0
    fi

    current_time="$(date +%s)"
    if (( current_time - started_at >= 300 )); then
      echo "Manual approval window expired without $APPROVAL_FILE." >> "$LOG_FILE"
      if [[ -x "$NOTIFY_SCRIPT" ]]; then
        "$NOTIFY_SCRIPT" "$ROLE" "$COMPANY" "approval_timeout" >> "$LOG_FILE" 2>&1 || true
      fi
      return 1
    fi

    sleep 10
  done
}

if [[ "$ACTION" == "apply" ]]; then
  if is_enabled "$MANUAL_APPROVAL"; then
    if ! wait_for_manual_approval; then
      echo "--- Run Finished (manual approval not received): $(date) ---" >> "$LOG_FILE"
      echo "Scout run paused without approval. Log saved to: $LOG_FILE"
      exit 0
    fi
  fi

  echo "--- I/O Handler Started: $(date) ---" >> "$LOG_FILE"
  if ! python3 "$VAULT_PATH/scripts/apply_io_handler.py" --payload-file "$PAYLOAD_FILE" >> "$LOG_FILE" 2>&1; then
    echo "--- I/O Handler Failed: $(date) ---" >> "$LOG_FILE"
    exit 1
  fi

  if [[ -x "$APPLY_MACRO_PATH" ]]; then
    echo "--- BrowserOS Apply Macro Started: $(date) ---" >> "$LOG_FILE"
    if ! "$APPLY_MACRO_PATH" "${MACRO_ARGS[@]}" "$PAYLOAD_FILE" "$VAULT_PATH/active_application_context/staged_application_resume.pdf" >> "$LOG_FILE" 2>&1; then
      echo "--- BrowserOS Apply Macro Failed: $(date) ---" >> "$LOG_FILE"
      exit 1
    fi

    if [[ -x "$NOTIFY_SCRIPT" ]]; then
      "$NOTIFY_SCRIPT" "$ROLE" "$COMPANY" >> "$LOG_FILE" 2>&1 || true
    fi
  else
    echo "BrowserOS apply macro not configured at $APPLY_MACRO_PATH." >> "$LOG_FILE"
  fi
else
  echo "Scout action was '$ACTION'; apply macro not executed." >> "$LOG_FILE"
fi

echo "--- Run Finished: $(date) ---" >> "$LOG_FILE"
echo "Scout run completed successfully. Log saved to: $LOG_FILE"
