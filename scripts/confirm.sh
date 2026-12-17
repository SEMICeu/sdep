#!/usr/bin/env bash
# Show the context and ask for confirmation, before a target that changes data.
# Skips the question in CI, so add a stronger check (e.g. type yes) where needed.
#
# Usage:
#   scripts/confirm.sh <target> <description> [KEY=VALUE ...]
#
# Example:
#   scripts/confirm.sh postgres-activities-delete "delete activities" "Database=sdep-data" "Platform=my-platform"
set -euo pipefail

TARGET="${1:?Usage: $0 <target> <description> [KEY=VALUE ...]}"
DESCRIPTION="${2:?Usage: $0 <target> <description> [KEY=VALUE ...]}"
shift 2

echo "Environment: local"
for kv in "$@"; do
  printf "%-13s%s\n" "${kv%%=*}:" "${kv#*=}"
done

if [ -n "${CI:-}" ]; then
  echo ""
  echo "CI detected, skipping confirmation for $TARGET ($DESCRIPTION)"
else
  echo ""
  read -r -p "Proceed with $TARGET ($DESCRIPTION)? [Y/n] " confirm
  case "$confirm" in
    # Exit non-zero, so make stops before the next recipe line (the action itself)
    [nN]*) echo "Aborted."; exit 1 ;;
  esac
fi
