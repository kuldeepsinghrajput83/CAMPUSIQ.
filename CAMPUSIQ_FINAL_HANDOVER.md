# CAMPUSIQ — Final Handover (Parts 1–3)

Companion documents: `CAMPUSIQ_PART1_HANDOVER.md` (core platform), `CAMPUSIQ_PART2_HANDOVER.md` (growth, placements, analytics).
This document covers the whole system as it ships after Phase 3B.

## 1. Status at a glance
| Area | Status | Evidence |
|---|---|---|
| Core platform: auth, RBAC, academics (configurable SGPA/CGPA), attendance, rankings, dashboards | Complete | 71 tests |
| Growth, placements (auto-eligibility), analytics | Complete | 45 tests |
| AI engine: risk predictor (rules + scikit-learn), placement readiness, LLM/fallback advisor, auto alerts | Complete | 36 tests (LLM HTTP mocked) |
| PDF reports (transcript, résumé summary), email outbox + worker, health check | Complete | 23 tests |
| Production config (DEBUG off, HTTPS headers, WhiteNoise, Gunicorn) | Verified locally on SQLite | `check --deploy` clean; gunicorn run: HTTP→HTTPS redirect, HSTS, hashed static files, login |
| Docker (Dockerfiles, Compose, Nginx) | **Written, not executed** — no Docker engine in the build environment | YAML parses; see §9 for the first-run checklist |
| React frontend | Production build passes; **not browser-tested** | `npm run build` |

**Backend test run (SQLite, build environment): `Ran 175 tests … OK`, line coverage 91 %.** PostgreSQL, live SMTP, a live LLM, Docker/Nginx and the UI in a browser were **not** exercised here.

## 2. Architecture
```mermaid
flowchart LR
    U["Browser<br/>React SPA"] -->|HTTPS| TLS["TLS terminator<br/>(cloud LB / Caddy / Traefik)"]
    TLS -->|"HTTP + X-Forwarded-Proto"| N["web: Nginx<br/>SPA + reverse proxy"]
    N -->|"/api/ /admin/ /static/"| G["backend: Gunicorn<br/>Django + DRF + WhiteNoise"]
    G --> DB[("PostgreSQL 16")]
    W["worker: run_worker<br/>email outbox + daily jobs"] --> DB
    W -->|SMTP| M[("Mail server")]
    G -.->|"optional, de-identified facts"| L[("LLM API<br/>Anthropic / OpenAI-compatible")]
    G -->|joblib model blobs| DB
```
```mermaid
flowchart TB
    subgraph Core["Part 1 — core"]
      ACC[accounts<br/>users, RBAC, CSV import] --- ACA[academics<br/>grading, marks, backlogs]
      ACA --- ATT[attendance<br/>sessions, corrections]
      ACA --- RNK[rankings<br/>tie-aware, k-anonymous]
      AUD[audit<br/>audit log, notifications]
    end
    subgraph Growth["Part 2"]
      GRO[growth<br/>skills, verification, score] --> PLC[placements<br/>eligibility, applications]
      PLC --> ANA[analytics<br/>aggregated only]
    end
    subgraph Intelligence["Part 3"]
      AI[ai_engine<br/>risk, readiness, advisor] 
      REP[reports<br/>PDF]
      MSG[messaging<br/>email outbox]
    end
    ACA --> GRO
    ACA --> AI
    ATT --> AI
    GRO --> AI
    PLC --> AI
    ACA --> REP
    GRO --> REP
    AUD -->|"Notification post_save"| MSG
    AI -->|alerts| AUD
    ACA -->|results| AUD
    PLC -->|status updates| AUD
```
**Design rules that hold everywhere**
* Business logic lives in each app's `services.py`; views validate, authorise and serialise.
* Data scope is enforced server-side: students see only their own rows; faculty see only students in batches they are actively assigned to (`accounts.access.assigned_students_qs`); admins see all.
* Anything aggregated for non-admins applies the k-anonymity threshold `RANKING_MIN_GROUP_SIZE` (default 3). No endpoint returns another student's rank, marks or risk to a student.
* Emails are never sent inline in a request: events create `Notification` rows → a signal writes `EmailOutbox` rows in the same transaction → the worker delivers with exponential back-off.

## 3. Repository layout
```
CAMPUSIQ/
├─ docker-compose.yml  .env.example
├─ CAMPUSIQ_PART1_HANDOVER.md  CAMPUSIQ_PART2_HANDOVER.md  CAMPUSIQ_FINAL_HANDOVER.md
├─ backend/   Dockerfile  gunicorn.conf.py  docker-entrypoint.sh  requirements.txt  requirements-dev.txt  .env.example
│  ├─ campusiq/    settings.py urls.py api_v1.py dashboard.py health.py exceptions.py pagination.py utils.py
│  ├─ accounts/ academics/ attendance/ rankings/ audit/        (Part 1)
│  ├─ growth/ placements/ analytics/                            (Part 2)
│  ├─ ai_engine/   features.py ml.py risk.py readiness.py advisor.py services.py views.py management/commands/{scan_risk,train_models}.py
│  ├─ reports/     pdf.py views.py urls.py
│  ├─ messaging/   models.py services.py signals.py views.py management/commands/{send_emails,queue_low_attendance_alerts,run_worker}.py
│  ├─ audit/management/commands/api_index.py   (prints the live endpoint table)
│  └─ tests/       13 modules, 175 tests
└─ frontend/  Dockerfile  nginx.conf  package.json  src/{services,context,routes,layouts,components,pages,hooks,utils}
```

## 4. Feature internals worth knowing
**AI risk predictor** (`ai_engine/risk.py`) — features per student: attendance %, internal-marks %, SGPA drop vs previous semester, active backlogs.
Rule score = sum of banded points (e.g. attendance <50 % = 0.40). If a model exists, final probability = 0.4 × rules + 0.6 × model (`AI_RISK_BLEND_ML`). Levels: HIGH ≥ 0.6, MEDIUM ≥ 0.3 (`AI_RISK_THRESHOLDS`); rule probability ≥ 0.75 forces HIGH so the model can never dilute a hard rule.
Top factors combine rule share and model contribution (logistic: coefficient × z-score; forest: importance × z × risk direction).
Training data = every published (student, semester): features known *before* the external exam → label "semester FAIL". Needs ≥ 40 samples with ≥ 8 of each class (`AI_MIN_TRAINING_SAMPLES`); otherwise training is refused and rules stay in force. Holdout metrics (accuracy/precision/recall/AUC) are stored with each model version.
**Alerts**: assessing a student creates a `RiskAssessment`; a *transition into HIGH* notifies the faculty assigned to the student's batch plus all admins (once per transition). Staff dashboards auto-assess stale students (>24 h); `scan_risk` / the worker does it daily.
**Placement readiness**: weighted components (CGPA 30, backlogs 15, skills 20, projects 15, internships 20) with specific gap advice (weakest subjects, backlog codes, points needed) and "closest open drives"; blended 50/50 with a model once ≥ 30 applicants with outcomes exist.
**AI advisor**: facts are de-identified (no name, enrolment number, email, phone) and sent to the configured LLM (`AI_LLM_PROVIDER=anthropic|openai`). Any failure (no key, HTTP error, bad JSON, schema mismatch) falls back to a deterministic plan built from the same facts. Plans are cached per student for `AI_ADVISOR_COOLDOWN_MINUTES`.
**Models are stored in the database** (`ai_engine_trainedmodel.blob`, joblib). They are only ever written by our trainer; never load blobs from untrusted sources.
**Email kinds** (title-matched): RESULT, PLACEMENT, LOW_ATTENDANCE enabled by default; RISK (faculty/admin alerts) opt-in via `EMAIL_NOTIFY_KINDS`.
**PDFs**: `/reports/me/transcript/`, `/reports/me/resume/` (and staff variants for assigned students). Generated on demand with ReportLab, XML-escaped, `Cache-Control: no-store`, audited. They are summaries, not official university documents (footer says so).

## 5. Complete API index (`/api/v1/…`, 117 routes)
DRF router index pages are omitted. Regenerate any time with `python manage.py api_index`. Auth: `Authorization: Bearer <access token>`.

| Endpoint | Methods | Access |
|---|---|---|
| `/api/v1/academics/assessments/` | GET, POST | Assigned faculty / admin |
| `/api/v1/academics/assessments/{id}/` | DELETE, GET, PATCH, PUT | Assigned faculty / admin |
| `/api/v1/academics/assignments/` | GET, POST | Read: admin / own faculty · Write: admin · students list: assigned faculty |
| `/api/v1/academics/assignments/{id}/` | DELETE, GET, PATCH, PUT | Read: admin / own faculty · Write: admin · students list: assigned faculty |
| `/api/v1/academics/assignments/{id}/students/` | GET | Assigned faculty / admin (roster for marks & attendance entry) |
| `/api/v1/academics/backlogs/` | GET | Assigned faculty / admin |
| `/api/v1/academics/batches/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/batches/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/branches/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/branches/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/courses/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/courses/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/departments/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/departments/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/enrollments/` | GET, POST | Admin |
| `/api/v1/academics/enrollments/bulk/` | POST | Admin |
| `/api/v1/academics/enrollments/{id}/` | DELETE | Admin |
| `/api/v1/academics/grading-rules/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/grading-rules/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/me/backlogs/` | GET | Student (own data) |
| `/api/v1/academics/me/results/` | GET | Student (own data) |
| `/api/v1/academics/results/bulk/` | POST | Assigned faculty / admin |
| `/api/v1/academics/semester-results/compute/` | POST | Admin |
| `/api/v1/academics/semesters/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/semesters/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/academics/students/{id}/transcript/` | GET | Assigned faculty / admin |
| `/api/v1/academics/subjects/` | GET, POST | Read: any user · Write: admin |
| `/api/v1/academics/subjects/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: admin |
| `/api/v1/ai/advisor/me/` | GET, POST | Student |
| `/api/v1/ai/models/` | GET | Admin |
| `/api/v1/ai/models/train/` | POST | Admin |
| `/api/v1/ai/readiness/me/` | GET | Student |
| `/api/v1/ai/readiness/students/{id}/` | GET | Assigned faculty / admin |
| `/api/v1/ai/readiness/summary/` | GET | Assigned faculty / admin |
| `/api/v1/ai/risk/me/` | GET | Student |
| `/api/v1/ai/risk/scan/` | POST | Admin |
| `/api/v1/ai/risk/students/` | GET | Assigned faculty / admin |
| `/api/v1/ai/risk/students/{id}/` | GET | Assigned faculty / admin |
| `/api/v1/ai/risk/summary/` | GET | Assigned faculty / admin |
| `/api/v1/analytics/attendance-vs-cgpa/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/branches/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/cgpa-vs-placement/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/departments/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/overview/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/package-distribution/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/analytics/semester-trends/` | GET | Faculty (own department) / admin — aggregated, k-anonymous |
| `/api/v1/attendance/corrections/` | GET, POST | List: all roles (scoped) · Create: student |
| `/api/v1/attendance/corrections/{id}/review/` | POST | Assigned faculty / admin |
| `/api/v1/attendance/me/daily/` | GET | Student (own data) |
| `/api/v1/attendance/me/monthly/` | GET | Student (own data) |
| `/api/v1/attendance/me/records/` | GET | Student (own data) |
| `/api/v1/attendance/me/summary/` | GET | Student (own data) |
| `/api/v1/attendance/reports/overview/` | GET | Admin |
| `/api/v1/attendance/reports/student/{id}/` | GET | Assigned faculty / admin |
| `/api/v1/attendance/reports/subject/` | GET | Assigned faculty / admin |
| `/api/v1/attendance/sessions/` | GET, POST | Create: faculty · Read/patch: assigned faculty (admin read) |
| `/api/v1/attendance/sessions/{id}/` | GET | Create: faculty · Read/patch: assigned faculty (admin read) |
| `/api/v1/attendance/sessions/{id}/records/` | PATCH | Create: faculty · Read/patch: assigned faculty (admin read) |
| `/api/v1/audit/logs/` | GET | Admin |
| `/api/v1/auth/login/` | POST | Public (login is throttled) |
| `/api/v1/auth/logout/` | POST | Any authenticated user |
| `/api/v1/auth/me/` | GET, PATCH | Any authenticated user |
| `/api/v1/auth/password/change/` | POST | Any authenticated user |
| `/api/v1/auth/refresh/` | POST | Public (login is throttled) |
| `/api/v1/dashboard/admin/` | GET | Admin |
| `/api/v1/dashboard/faculty/` | GET | Admin |
| `/api/v1/dashboard/student/` | GET | Student |
| `/api/v1/faculty/` | GET, POST | Admin |
| `/api/v1/faculty/me/` | GET | Faculty |
| `/api/v1/faculty/me/students/` | GET | Faculty (own assigned students) |
| `/api/v1/faculty/{id}/` | DELETE, GET, PATCH, PUT | Admin |
| `/api/v1/growth/certifications/` | GET, POST | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/certifications/{id}/` | DELETE, GET, PATCH, PUT | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/certifications/{id}/verify/` | POST | Assigned faculty / admin |
| `/api/v1/growth/internships/` | GET, POST | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/internships/{id}/` | DELETE, GET, PATCH, PUT | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/internships/{id}/verify/` | POST | Assigned faculty / admin |
| `/api/v1/growth/my-skills/` | GET, POST | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/my-skills/{id}/` | DELETE, GET, PATCH, PUT | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/profile/` | GET | Student |
| `/api/v1/growth/projects/` | GET, POST | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/projects/{id}/` | DELETE, GET, PATCH, PUT | Write: student (own) · Read: student own / assigned faculty / admin |
| `/api/v1/growth/score/` | GET | Student |
| `/api/v1/growth/skills/` | GET, POST | Read: any user · Write: faculty/admin |
| `/api/v1/growth/skills/{id}/` | DELETE, GET, PATCH, PUT | Read: any user · Write: faculty/admin |
| `/api/v1/growth/students/{id}/profile/` | GET | Assigned faculty / admin |
| `/api/v1/growth/students/{id}/score/` | GET | Assigned faculty / admin |
| `/api/v1/growth/verifications/` | GET | Assigned faculty / admin |
| `/api/v1/messaging/outbox/` | GET | Admin |
| `/api/v1/messaging/outbox/retry-failed/` | POST | Admin |
| `/api/v1/messaging/test-email/` | POST | Admin |
| `/api/v1/notifications/` | GET | Any authenticated user (own) |
| `/api/v1/notifications/read-all/` | POST | Any authenticated user (own) |
| `/api/v1/notifications/{id}/read/` | POST | Any authenticated user (own) |
| `/api/v1/placements/applications/` | GET | Student own · faculty assigned · admin all |
| `/api/v1/placements/applications/bulk-status/` | POST | Faculty (assigned students) / admin |
| `/api/v1/placements/applications/{id}/` | GET | Student own · faculty assigned · admin all |
| `/api/v1/placements/companies/` | GET, POST | Read: any user (students: open drives + eligibility) · Write: faculty/admin |
| `/api/v1/placements/companies/{id}/` | DELETE, GET, PATCH, PUT | Read: any user (students: open drives + eligibility) · Write: faculty/admin |
| `/api/v1/placements/drives/` | GET, POST | Read: any user (students: open drives + eligibility) · Write: faculty/admin |
| `/api/v1/placements/drives/{id}/` | DELETE, GET, PATCH, PUT | Read: any user (students: open drives + eligibility) · Write: faculty/admin |
| `/api/v1/placements/drives/{id}/applicants/` | GET | Faculty (assigned students) / admin |
| `/api/v1/placements/drives/{id}/apply/` | POST | Student |
| `/api/v1/placements/drives/{id}/eligibility/` | GET | Student |
| `/api/v1/rankings/leaderboard/` | GET | Admin |
| `/api/v1/rankings/me/` | GET | Student (own rank + anonymised benchmarks) |
| `/api/v1/rankings/me/history/` | GET | Student (own rank + anonymised benchmarks) |
| `/api/v1/rankings/recompute/` | POST | Admin |
| `/api/v1/rankings/runs/` | GET | Admin |
| `/api/v1/reports/me/resume/` | GET | Student (own PDF) |
| `/api/v1/reports/me/transcript/` | GET | Student (own PDF) |
| `/api/v1/reports/students/{id}/resume/` | GET | Assigned faculty / admin (own PDF for students on `/me/`) |
| `/api/v1/reports/students/{id}/transcript/` | GET | Assigned faculty / admin (own PDF for students on `/me/`) |
| `/api/v1/students/` | GET, POST | Read: admin / assigned faculty · Write: admin |
| `/api/v1/students/import/` | POST | Admin |
| `/api/v1/students/me/` | GET | Student |
| `/api/v1/students/{id}/` | DELETE, GET, PATCH, PUT | Read: admin / assigned faculty · Write: admin |

## 6. Configuration reference (all env-driven; `.env.example` has every key, no secrets)
| Group | Variables |
|---|---|
| Core | `DJANGO_SECRET_KEY` (required when DEBUG=false), `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `LOG_LEVEL` |
| Database | `DB_ENGINE` (postgres/sqlite), `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_CONN_MAX_AGE` |
| HTTPS | `SECURE_SSL_REDIRECT` (default **true** when DEBUG=false), `TRUST_PROXY_SSL_HEADER`, `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD` |
| Gunicorn | `GUNICORN_WORKERS`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`, `FORWARDED_ALLOW_IPS` |
| Business rules | `ATTENDANCE_LOW_THRESHOLD`, `ATTENDANCE_LEAVE_COUNTS_AS_PRESENT`, `ATTENDANCE_CORRECTION_WINDOW_DAYS`, `RANKING_MIN_GROUP_SIZE`, `ACADEMIC_SUPPORT_SGPA_THRESHOLD`, `LOGIN_THROTTLE_RATE` |
| Email | `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `DEFAULT_FROM_EMAIL`, `EMAIL_NOTIFY_KINDS`, `EMAIL_SEND_SYNC`, `EMAIL_MAX_ATTEMPTS`, `LOW_ATTENDANCE_ALERT_COOLDOWN_DAYS`, `LOW_ATTENDANCE_MIN_SESSIONS`, `WORKER_EMAIL_INTERVAL`, `WORKER_DAILY_JOBS_INTERVAL` |
| AI | `AI_RISK_MODEL`, `AI_MIN_TRAINING_SAMPLES`, `AI_RISK_BLEND_ML`, `AI_RISK_HIGH`, `AI_RISK_MEDIUM`, `AI_LLM_PROVIDER`, `AI_LLM_API_KEY`, `AI_LLM_MODEL`, `AI_LLM_BASE_URL`, `AI_LLM_TIMEOUT`, `AI_ADVISOR_COOLDOWN_MINUTES` |
| Docker | `HTTP_PORT`, `VITE_API_BASE_URL` (build arg, default `/api/v1`) |

## 7. Local development (Windows)
```bat
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
:: set DJANGO_SECRET_KEY, DB_PASSWORD; DJANGO_DEBUG=true for local work
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
:: second terminal
cd frontend && copy .env.example .env && npm install && npm run dev
```
**Run the tests**
```bat
cd backend
venv\Scripts\activate
python manage.py test                                   :: all 175
python manage.py test tests.test_ai tests.test_messaging tests.test_reports   :: Phase 3 only (59)
set DB_ENGINE=postgres && python manage.py test         :: against PostgreSQL (needs CREATEDB)
coverage run --source=. manage.py test && coverage report
python manage.py check --deploy                         :: set DJANGO_DEBUG=false first
```
| Module | Tests | Module | Tests |
|---|---|---|---|
| test_auth | 14 | test_growth | 12 |
| test_rbac | 10 | test_placements | 24 |
| test_grading | 13 | test_analytics | 9 |
| test_attendance | 12 | test_ai | 36 |
| test_rankings | 10 | test_reports | 7 |
| test_import | 8 | test_messaging | 16 |
| test_people | 4 | **Total** | **175** |

## 8. Docker deployment
Services: `db` (PostgreSQL 16, not published), `backend` (Gunicorn; the only service that runs migrations), `worker` (`run_worker`), `web` (Nginx; the only published port), optional `backend-test` (profile `test`).
```bash
# 1. configure
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"     # -> DJANGO_SECRET_KEY
#    edit .env: DB_PASSWORD, DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, CORS_ALLOWED_ORIGINS, SITE_URL, SMTP settings

# 2. build and start
docker compose build
docker compose up -d
docker compose ps                                  # backend/web should become "healthy"
docker compose logs -f backend worker

# 3. first admin + sanity checks
docker compose exec backend python manage.py createsuperuser      # becomes role ADMIN
curl -i http://localhost:8080/api/v1/health/                      # {"status": "ok"}
# open http://localhost:8080  (admin site: /admin/)

# 4. day-2 operations
docker compose exec backend python manage.py train_models         # when enough history exists
docker compose exec backend python manage.py scan_risk
docker compose exec backend python manage.py send_emails          # manual flush (worker does this every 30 s)
docker compose --profile test run --rm backend-test               # full test suite inside Docker (PostgreSQL)
docker compose pull && docker compose build --pull && docker compose up -d    # upgrade (migrations run on backend start)
docker compose down                                                # stop (keeps data); add -v ONLY to destroy the database volume
```
**HTTPS.** The container speaks HTTP; terminate TLS in front of it (cloud load balancer, Caddy, Traefik, …) and forward `X-Forwarded-Proto: https`. Then set in `.env`: `SECURE_SSL_REDIRECT=true`, `TRUST_PROXY_SSL_HEADER=true`, `SECURE_HSTS_SECONDS=31536000`, and use `https://` in `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `SITE_URL`. Do **not** enable the redirect while serving plain HTTP directly — every request will redirect to HTTPS. `/api/v1/health/` is exempt so health checks keep working.
**Scaling.** Run more `backend` replicas behind Nginx (the worker must stay at exactly one replica for the daily jobs; email delivery itself is safe with several because rows are claimed with `SELECT … FOR UPDATE SKIP LOCKED`).

## 9. Backup & restore (PostgreSQL)
Everything of value is in the `pgdata` volume. Models and uploads-free design means **no other volume needs backing up**.

**Backup — Linux / macOS / Git-Bash** (custom format, compressed, restorable selectively):
```bash
set -a; . ./.env; set +a
docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc > "campusiq_$(date +%F_%H%M).dump"
```
**Backup — Windows PowerShell** (avoid `>` redirection: PowerShell re-encodes binary output):
```powershell
docker compose exec -T db pg_dump -U campusiq -d campusiq -Fc -f /tmp/campusiq.dump
docker compose cp db:/tmp/campusiq.dump ".\campusiq_$(Get-Date -Format yyyy-MM-dd_HHmm).dump"
docker compose exec -T db rm /tmp/campusiq.dump
```
**Restore** (into the same or a fresh stack; stops writers first):
```bash
docker compose stop backend worker web
docker compose cp ./campusiq_2026-12-04_0200.dump db:/tmp/restore.dump
docker compose exec -T db pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --exit-on-error /tmp/restore.dump
docker compose exec -T db rm /tmp/restore.dump
docker compose up -d
```
**Restore into a brand-new empty database** (disaster recovery): `docker compose up -d db`, then run the `pg_restore` line above (the DB is created by the container from `DB_NAME`), then `docker compose up -d`.
**Verify a backup** (do this regularly): restore into a scratch database and count rows —
```bash
docker compose exec -T db createdb -U "$DB_USER" verify_restore
docker compose exec -T db pg_restore -U "$DB_USER" -d verify_restore --no-owner /tmp/restore.dump
docker compose exec -T db psql -U "$DB_USER" -d verify_restore -c "select count(*) from accounts_user;"
docker compose exec -T db dropdb -U "$DB_USER" verify_restore
```
**Automate** (host cron, daily 02:00, keep 14 days):
```cron
0 2 * * * cd /opt/campusiq && set -a && . ./.env && set +a && docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc > /backups/campusiq_$(date +\%F).dump && find /backups -name 'campusiq_*.dump' -mtime +14 -delete
```
Copy dumps off the host (object storage / another machine). A backup that lives only on the database server is not a backup. Treat dumps as sensitive: they contain student records and password hashes.

## 10. First-run checklist for a new deployment
1. Create the data model in order: Department → Branch → Course → Batch → Semesters → Subjects → **active GradingRule** → Faculty → FacultyAssignment → Students (CSV or API) → `academics/enrollments/bulk/` (Django admin at `/admin/` or the REST API).
2. `POST /api/v1/messaging/test-email/` as admin to confirm SMTP before relying on notifications.
3. Add a few skills to the catalog (`/api/v1/growth/skills/`).
4. After a few semesters of results exist: Admin dashboard → **Train risk model**; until then rule-based scoring is used (and clearly labelled).
5. Optional: set `AI_LLM_API_KEY` to enable the LLM advisor; without it students get the deterministic plan.

## 11. Security notes
* Passwords hashed with Django's PBKDF2 default; JWT access 15 min / refresh 7 days, rotating with blacklist; password change revokes all refresh tokens; login throttled.
* DEBUG off, `SECURE_*` headers, HSTS, secure cookies, `X-Frame-Options: DENY`, Nginx CSP; static files served by WhiteNoise with hashed names.
* The backend and database are not published to the host; only Nginx is.
* PII minimisation to the LLM; AI/analytics outputs for staff are aggregated or scoped; every export and bulk action is audit-logged.
* Secrets only via environment; `.env.example` files contain placeholders.
* **Rotate** `DJANGO_SECRET_KEY` and SMTP credentials if they ever leak (rotating the key logs everyone out).

## 12. Known limitations (consolidated)
1. **Not executed in the build environment:** PostgreSQL, Docker/Compose/Nginx, a real SMTP server, a real LLM call (HTTP layer tested with mocks), the UI in a browser. Treat the first Docker bring-up as a verification step (checklist: `docker compose ps` healthy → health URL → login → send test email → run `backend-test`).
2. Django is pinned to **5.2 LTS** (DRF 3.17 did not import on Django 6.1 at build time).
3. Part 1: re-entering marks re-publishes the semester result and re-sends the "result published" notification/email each time a complete semester is recomputed.
4. The risk model's labels are "failed that semester"; with small or very imbalanced history it is refused (rules apply). Backlog counts in training use "backlogs from earlier semesters", an approximation of the state at that time.
5. Readiness-model labels use *current* skills/projects with past placement outcomes (some leakage); it only blends in with enough data.
6. Analytics/readiness summaries compute per student in Python (capped at 1000 students per request); very large campuses need materialised aggregates.
7. The worker's daily jobs run on an interval timer (not wall-clock cron); restart resets the timer.
8. TLS is not terminated by the provided Nginx; Nginx CSP allows inline *styles* (React style props) but no inline scripts.
9. Access tokens remain valid up to 15 min after logout/password change; `must_change_password` is not yet enforced in the UI.
10. Frontend bundle ≈ 750 kB (no code splitting); dates in forms use browser local time.
11. PDF transcripts are summaries without signatures/seals; they are not official documents.
