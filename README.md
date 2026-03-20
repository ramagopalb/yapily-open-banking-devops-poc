# Yapily Open Banking DevOps Platform — POC

AWS + GCP dual-cloud infrastructure for the Yapily open banking API platform. Demonstrates
the full DevOps stack: Terraform IaC, Ansible configuration management, Jenkins CI/CD
(build → scan → deploy → verify), Grafana observability dashboards, automated PostgreSQL
backups, and a Go health check CLI — matching Yapily's multi-cloud, API-infrastructure-first
engineering culture.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     Jenkins CI/CD Pipeline                      │
│  Code → SonarQube → Trivy Scan → Docker Build →                │
│  ECR Push + GCR Push → EKS Deploy → Smoke Test → Prod Canary   │
└────────────────────────┬────────────────────────────────────────┘
                         │
            ┌────────────┴────────────┐
            ▼                         ▼
  ┌──────────────────┐      ┌──────────────────┐
  │   AWS (Primary)  │      │   GCP (Failover) │
  │                  │      │                  │
  │  EKS (Kubernetes)│      │  GKE (Kubernetes)│
  │  RDS PostgreSQL  │      │  Cloud SQL PG15  │
  │  + Read Replica  │      │  + Read Replica  │
  │  S3 API Logs     │      │  GCS API Logs    │
  │  CloudWatch      │      │  Cloud Monitoring│
  └──────────────────┘      └──────────────────┘
            │                         │
            └────────────┬────────────┘
                         ▼
               Grafana Dashboards
          (API availability, P95 latency,
           error budgets, DB health)
```

## Repository Structure

```
.
├── terraform/
│   ├── aws/          # EKS + RDS + VPC + S3
│   └── gcp/          # GKE + Cloud SQL + GCS
├── ansible/
│   └── configure_nodes.yml   # Linux hardening, Node Exporter, sysctl tuning
├── jenkins/
│   └── Jenkinsfile           # Build → scan → ECR/GCR push → EKS deploy → canary prod
├── monitoring/
│   └── grafana_dashboards.py # Provision dashboards + alerting rules via Grafana API
└── scripts/
    ├── db_backup.sh          # PostgreSQL backup to S3 + GCS with integrity verification
    └── platform_health.go    # Go CLI: API/DB/EKS/bank connectivity health checks
```

## Key Features

### Dual-Cloud Infrastructure (AWS + GCP)
- **AWS:** VPC (multi-AZ), EKS 1.29 (ON_DEMAND), RDS PostgreSQL 15 (Multi-AZ prod, Performance Insights, read replica), S3 (versioned, SSE-AES256)
- **GCP:** VPC + NAT, GKE (private nodes, Workload Identity, Managed Prometheus), Cloud SQL PG15 (REGIONAL, PITR, slow query logging), GCS (versioned, lifecycle tiers)
- Both clouds deploy identically with Terraform modules — new environment = `terraform apply -var env=new-env`

### Jenkins CI/CD Pipeline
- SonarQube code quality gate (blocks on quality failures)
- Trivy container scan (blocks on HIGH/CRITICAL CVEs)
- Parallel ECR + GCR push (both registries stay in sync)
- Staging smoke test with automatic rollback on failure
- Canary production deployment (20% traffic, 5-minute soak, then full rollout)
- Human approval gate before production

### Ansible Configuration Management
- Linux performance tuning: sysctl (somaxconn, TCP keepalives, file descriptors)
- Security hardening: SSH key-only auth, no root login, UFW/firewalld rules
- Node Exporter deployment (Prometheus metrics from every node)
- Fluent Bit log shipping to CloudWatch

### Grafana Observability
Provisioned via Python API:
- API availability stat panels (SLO 99.9%)
- Error budget gauge (30-day burn rate)
- P95 latency per bank API call (Yapily connects to 1000+ banks — latency varies by institution)
- PostgreSQL active connections + replication lag
- EKS node CPU/memory utilisation
- Alert rules: API error rate > 0.1%, P95 > 500ms, DB replication lag > 30s

### PostgreSQL Backup Automation
- `pg_dump | gzip` with integrity verification (gzip test + table count check)
- Upload to S3 (STANDARD_IA storage class, SSE-AES256) with optional GCS mirror
- 7-day retention with automated cleanup
- Slack notifications on success and failure

### Go Health Check CLI
```bash
./platform_health \
  --env staging \
  --cluster staging-yapily-eks \
  --region eu-west-2 \
  --api-url http://yapily-api.staging.svc:8080 \
  --db-dsn "host=yapily-postgres.internal dbname=yapily_banking user=yapily_admin"

# Output:
# ✓ [OK      ] API Health           HTTP 200 in 45ms
# ✓ [OK      ] Bank Connectivity    institutions endpoint HTTP 200 in 120ms
# ✓ [OK      ] EKS Nodes            3/3 nodes Ready
# ✓ [OK      ] Database             active=12/500 (2.4%) latency=8ms
# Overall: OK
```

## Quick Start

### Deploy AWS Infrastructure
```bash
cd terraform/aws
terraform init
terraform plan -var env=staging
terraform apply -var env=staging
```

### Deploy GCP Infrastructure
```bash
cd terraform/gcp
terraform init
terraform plan -var project_id=my-project -var env=staging
terraform apply -var project_id=my-project -var env=staging
```

### Configure Nodes (Ansible)
```bash
cd ansible
ansible-playbook configure_nodes.yml \
  -i inventory/staging.ini \
  --tags "security,tuning,monitoring"
```

### Provision Grafana Dashboards
```bash
python monitoring/grafana_dashboards.py \
  --grafana-url http://grafana.monitoring.svc:3000 \
  --api-key glsa_xxxx
```

### Run Database Backup
```bash
DB_HOST=yapily-postgres.internal \
PGPASSWORD=secret \
S3_BUCKET=yapily-backups \
ENV=staging \
bash scripts/db_backup.sh
```
