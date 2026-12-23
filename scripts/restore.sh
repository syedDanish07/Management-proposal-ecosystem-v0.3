#!/usr/bin/env bash
# Company A — Management Proposal Ecosystem: restore script.
# Usage: scripts/restore.sh backups/backup_YYYYMMDDTHHMMSSZ
set -euo pipefail
cd "$(dirname "$0")/.."

SRC="${1:-}"
if [ -z "$SRC" ] || [ ! -d "$SRC" ]; then
  echo "Usage: scripts/restore.sh <backup-folder>"
  exit 1
fi

echo "This will OVERWRITE the current database, private uploads, skill files, KB and reference"
echo "from: $SRC"
read -r -p "Type YES to continue: " CONFIRM
if [ "$CONFIRM" != "YES" ]; then echo "Cancelled."; exit 1; fi

DB_PATH="${MPE_DB_PATH:-data/proposal_ecosystem.db}"
mkdir -p "$(dirname "$DB_PATH")"
if [ -f "$SRC/proposal_ecosystem.db" ]; then
  cp -p "$SRC/proposal_ecosystem.db" "$DB_PATH"
fi

for d in private_uploads resources/skill_files resources/knowledge_base reference; do
  if [ -d "$SRC/$d" ]; then
    mkdir -p "$d"
    cp -rp "$SRC/$d/." "$d/" 2>/dev/null || true
  fi
done

echo "Restore complete from $SRC"
echo "Verify with: sha256sum -c <(grep -E '^[0-9a-f]{64}' '$SRC/MANIFEST.txt' | sed 's#  .*/#  #') || true"
