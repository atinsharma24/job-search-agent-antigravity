#!/bin/bash

load_vault_env() {
  local script_dir vault_path env_path
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  vault_path="$(cd "$script_dir/.." && pwd)"
  env_path="$vault_path/.env"

  if [[ -f "$env_path" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$env_path"
    set +a
  fi
}
