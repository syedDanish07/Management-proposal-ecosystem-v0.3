# Persistence, Backup and Recovery — Company A Management Proposal Ecosystem

> Personal internship training project. Not an official Yayasan Sarawak system. Company A is fictional.

## 1. What persists, and where

| Data | Location | Notes |
| :--- | :--- | :--- |
| Database (users, proposals, answers, evidence metadata, reviews, audit, KB, skill-file versions, AI outputs) | data/proposal_ecosystem.db (SQLite) | Runtime data — not committed to git |
| Private evidence uploads | private_uploads/ | Not committed; never publicly served |
| Verified document snapshots (PDF + DOCX) | private_uploads/snapshots/ | Immutable copies created on a Verified decision |
| Skill File working copies | resources/skill_files/ | Byte-for-byte; hashes verified |
| Knowledge Base content | DB tables kb_documents / kb_versions | Separate from Skill Files |
| Original reference materials | reference/ | Unmodified originals (prompt, workbook, 3 Skill Files) |

## 2. Free-tier limitations (stated honestly)

Free managed hosting tiers do not guarantee permanent storage:

- The SQLite file may be lost if the instance is reclaimed, redeployed without a persistent volume, or suspended for inactivity.
- private_uploads/ may be lost the same way unless a persistent volume or object storage is attached.
- Free database / storage services can have storage caps, inactivity pauses, or expiry policies.
- There is no SLA on free tiers.

For real internal use, host on an office machine/server with controlled backups, or use managed storage with a documented retention policy.

## 3. Backup

Run:  ./scripts/backup.sh

It writes backups/backup_<UTC timestamp>/ containing:

- proposal_ecosystem.db (via sqlite3 .backup when available, else a file copy)
- private_uploads/ (including snapshots/)
- resources/skill_files/, resources/knowledge_base/, reference/
- MANIFEST.txt with SHA-256 hashes of every backed-up file

Copy the backup folder somewhere separate from the primary machine/storage (different drive, bucket, or provider).
A backup on the same disk does not protect against disk loss.

## 4. Recovery

Run:  ./scripts/restore.sh backups/backup_<timestamp>

It asks for confirmation (YES), then restores the DB and the folders listed above.
Verify the backup first with the manifest: see MANIFEST.txt in the backup folder and compare hashes with sha256sum.

## 5. What was actually exercised (evidence)

- Backup created: backups/backup_20261223T022613Z — DB, private_uploads/, reference/, MANIFEST.txt
- Manifest check: all entries OK (including DB, snapshots, reference originals, three Skill Files)
- Restore completed (RESTORE EXIT=0)
- Test suite after restore: 29 passed
- The Verified snapshot in private_uploads/snapshots/ was preserved across backup and restore

## 6. Not guaranteed

- Recovery of a backup stored on the same disk/instance that failed.
- Recovery if no backup was taken before a free-tier instance was reclaimed.
- Migration to PostgreSQL: not implemented (SQLite is used); a future switch would use the same schema and a migration step.
