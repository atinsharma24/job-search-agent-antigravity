#!/bin/bash

set -euo pipefail

# shellcheck source=/dev/null
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/load_env.sh"
load_vault_env

ROLE="${1:-Unknown Role}"
COMPANY="${2:-Unknown Company}"
EVENT="${3:-applied}"
TITLE="Job Scout"
MESSAGE="Applied to ${ROLE} at ${COMPANY}"

if [[ "${DRY_RUN:-}" == "1" ]]; then
  TITLE="Job Scout [DRY RUN]"
fi

case "$EVENT" in
  approval_requested)
    TITLE="${TITLE}: Approval Required"
    MESSAGE="Approval required for ${ROLE} at ${COMPANY}. Create active_application_context/manual_approval.approved within 5 minutes."
    ;;
  approval_timeout)
    TITLE="${TITLE}: Approval Expired"
    MESSAGE="Approval window expired for ${ROLE} at ${COMPANY}."
    ;;
esac

osascript <<EOF
display notification "${MESSAGE}" with title "${TITLE}"
EOF
