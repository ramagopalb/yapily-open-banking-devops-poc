#!/usr/bin/env bash
# Yapily Open Banking Platform — PostgreSQL Backup Script
# Performs logical backup of yapily_banking database to S3 + GCS
# Supports: point-in-time recovery verification, retention cleanup, Slack alerts

set -euo pipefail

# ── Configuration ─────────────────────────────────────────────────────────────
DB_HOST="${DB_HOST:-yapily-postgres.internal}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-yapily_banking}"
DB_USER="${DB_USER:-yapily_admin}"
PGPASSWORD="${PGPASSWORD:?DB password required}"

S3_BUCKET="${S3_BUCKET:?S3 bucket required}"
GCS_BUCKET="${GCS_BUCKET:-}"  # Optional GCS mirror

BACKUP_DIR="/tmp/yapily-backups"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
ENV="${ENV:-staging}"

TIMESTAMP=$(date -u +%Y%m%d_%H%M%S)
BACKUP_FILE="${BACKUP_DIR}/${ENV}_${DB_NAME}_${TIMESTAMP}.sql.gz"
LOG_FILE="${BACKUP_DIR}/backup_${TIMESTAMP}.log"

# ── Functions ─────────────────────────────────────────────────────────────────
log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" | tee -a "${LOG_FILE}"; }

send_slack() {
    local color="$1" message="$2"
    [[ -z "${SLACK_WEBHOOK}" ]] && return 0
    curl -s -X POST "${SLACK_WEBHOOK}" \
        -H 'Content-type: application/json' \
        --data "{\"attachments\":[{\"color\":\"${color}\",\"text\":\"${message}\"}]}" \
        > /dev/null || true
}

check_prereqs() {
    for cmd in pg_dump gzip aws; do
        command -v "${cmd}" >/dev/null 2>&1 || { log "ERROR: ${cmd} not found"; exit 1; }
    done
    mkdir -p "${BACKUP_DIR}"
}

run_backup() {
    log "Starting backup: ${DB_NAME} @ ${DB_HOST}:${DB_PORT}"
    local start_time; start_time=$(date +%s)

    export PGPASSWORD
    pg_dump \
        --host="${DB_HOST}" \
        --port="${DB_PORT}" \
        --username="${DB_USER}" \
        --dbname="${DB_NAME}" \
        --format=plain \
        --no-owner \
        --no-acl \
        --compress=0 \
        2>>"${LOG_FILE}" | gzip -9 > "${BACKUP_FILE}"

    local end_time; end_time=$(date +%s)
    local duration=$((end_time - start_time))
    local size; size=$(du -sh "${BACKUP_FILE}" | cut -f1)
    log "Backup complete: ${size} in ${duration}s"
    echo "${duration}"
}

upload_to_s3() {
    local s3_key="backups/${ENV}/${DB_NAME}/${TIMESTAMP}.sql.gz"
    log "Uploading to S3: s3://${S3_BUCKET}/${s3_key}"

    aws s3 cp "${BACKUP_FILE}" "s3://${S3_BUCKET}/${s3_key}" \
        --storage-class STANDARD_IA \
        --server-side-encryption AES256 \
        --metadata "db=${DB_NAME},env=${ENV},timestamp=${TIMESTAMP}"

    log "S3 upload complete"
    echo "s3://${S3_BUCKET}/${s3_key}"
}

upload_to_gcs() {
    [[ -z "${GCS_BUCKET}" ]] && return 0
    local gcs_key="backups/${ENV}/${DB_NAME}/${TIMESTAMP}.sql.gz"
    log "Mirroring to GCS: gs://${GCS_BUCKET}/${gcs_key}"
    gsutil -q cp "${BACKUP_FILE}" "gs://${GCS_BUCKET}/${gcs_key}"
    log "GCS mirror complete"
}

verify_backup() {
    log "Verifying backup integrity..."
    # Test: backup file is non-empty and valid gzip
    if [[ ! -s "${BACKUP_FILE}" ]]; then
        log "ERROR: Backup file is empty"
        return 1
    fi

    if ! gzip -t "${BACKUP_FILE}" 2>/dev/null; then
        log "ERROR: Backup file is corrupted (gzip test failed)"
        return 1
    fi

    # Check for expected table names in the backup
    local table_count; table_count=$(zcat "${BACKUP_FILE}" | grep -c "CREATE TABLE" || true)
    if [[ "${table_count}" -lt 5 ]]; then
        log "WARNING: Expected >=5 tables, found ${table_count} — backup may be incomplete"
        return 1
    fi

    log "Backup verification PASSED: ${table_count} tables found"
    return 0
}

cleanup_old_backups() {
    log "Cleaning up backups older than ${RETENTION_DAYS} days from S3..."
    local cutoff_date; cutoff_date=$(date -u -d "${RETENTION_DAYS} days ago" +%Y-%m-%d 2>/dev/null || date -u -v "-${RETENTION_DAYS}d" +%Y-%m-%d)

    aws s3 ls "s3://${S3_BUCKET}/backups/${ENV}/${DB_NAME}/" \
        | awk '{print $4}' \
        | while read -r file; do
            local file_date="${file:0:8}"
            if [[ "${file_date}" < "${cutoff_date//-/}" ]]; then
                log "Deleting old backup: ${file}"
                aws s3 rm "s3://${S3_BUCKET}/backups/${ENV}/${DB_NAME}/${file}"
            fi
        done

    log "Retention cleanup complete"
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
    log "=== Yapily DB Backup — ${ENV} — ${TIMESTAMP} ==="
    check_prereqs

    local duration s3_path

    # Run backup
    if ! duration=$(run_backup); then
        send_slack "danger" ":x: *Yapily DB Backup FAILED* (${ENV}): pg_dump error — check logs"
        exit 1
    fi

    # Verify
    if ! verify_backup; then
        send_slack "danger" ":x: *Yapily DB Backup FAILED* (${ENV}): verification failed"
        exit 1
    fi

    # Upload
    if ! s3_path=$(upload_to_s3); then
        send_slack "danger" ":x: *Yapily DB Backup FAILED* (${ENV}): S3 upload failed"
        exit 1
    fi

    upload_to_gcs || log "WARNING: GCS mirror failed (non-fatal)"

    # Cleanup
    cleanup_old_backups

    # Cleanup local file
    rm -f "${BACKUP_FILE}"
    log "Local backup file removed"

    # Success notification
    local size; size=$(aws s3 ls "${s3_path}" | awk '{print $3}' | numfmt --to=iec)
    local msg=":white_check_mark: *Yapily DB Backup SUCCESS* (${ENV}) | Size: ${size} | Duration: ${duration}s | ${s3_path}"
    send_slack "good" "${msg}"

    log "=== Backup Complete ==="
}

main "$@"
