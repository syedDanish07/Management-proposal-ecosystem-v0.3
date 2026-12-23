#!/usr/bin/env bash
# Company A — Management Proposal Ecosystem: backup script.
# Copies DB + private uploads + skill files + knowledge base + reference originals
# into a timestamped folder under backups/.
set -euo pipefail
cd "$(dirname "$0")/.."

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="backups/backup_${STAMP}"
mkdir -p "$DEST"

DB_PATH="${MPE_DB_PATH:-data/proposal_ecosystem.db}"
if [ -f "$DB_PATH" ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$DB_PATH" ".backup '$DEST/proposal_ecosystem.db'"
  else
    cp -p "$DB_PATH" "$DEST/proposal_ecosystem.db"
  fi
fi

for d in private_uploads resources/skill_files resources/knowledge_base reference; do
  if [ -d "$d" ]; then
    mkdir -p "$DEST/$d"
    cp -rp "$d/." "$DEST/$d/" 2>/dev/null || true
  fi
done

{
  echo "Backup created: $STAMP"
  echo "Database: $DB_PATH"
  echo ""
  echo "SHA-256 manifest:"
  find "$DEST" -type f ! -name MANIFEST.txt -print0 | sort -z | xargs -0 sha256sum 2>/dev/null || true
} > "$DEST/MANIFEST.txt"

echo "Backup written to $DEST"
echo "Copy this folder somewhere separate from the primary machine/storage (different bucket, drive or provider)."
