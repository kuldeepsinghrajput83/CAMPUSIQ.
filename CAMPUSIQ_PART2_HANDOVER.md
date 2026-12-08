# CAMPUSIQ — Part 2 Handover (Growth, Placement & Analytics — Phases 2A/2B)

Builds on `CAMPUSIQ_PART1_HANDOVER.md`. **No Part 1 model was changed.** Part 1 files touched: `campusiq/settings.py` (3 apps + score weights), `campusiq/api_v1.py` (3 routes), `frontend/src/App.jsx`, the three `*Layout.jsx` nav lists, `AppLayout.jsx` (route links). New command: `audit/management/commands/api_index.py`.

## 1. Overview & status
| Area | Status |
|---|---|
| Backend apps `growth`, `placements`, `analytics` | Complete for Part 2 scope |
| Frontend (growth profile, placement portal, placement management, analytics) | Complete; **production build verified, not browser-tested** |
| Tests | **116 total (Part 1: 71 + Part 2: 45), all passing on SQLite** |
| PostgreSQL | Not executed here (no server available) — run the suite locally |

## 2. Completed vs incomplete
**Completed:** skills/projects/certifications/internships with faculty verification; companies, drives, applications with workflow; auto-eligibility engine; growth score; 7 anonymised analytics endpoints; frontend pages for all of it.
**Not built:** résumé/PDF export, email of shortlist results, drive-specific rounds/schedules, company self-service portal, skill-catalog suggestions by students, application withdrawal, frontend unit tests, analytics CSV export. (PDF/email arrive in Part 3B.)

## 3. New folder structure
```
backend/
├─ growth/       models.py services.py serializers.py views.py urls.py permissions.py admin.py migrations/
├─ placements/   models.py services.py serializers.py views.py urls.py admin.py migrations/
├─ analytics/    services.py views.py urls.py            (no tables; reads Part 1 + 2 data)
├─ audit/management/commands/api_index.py
└─ tests/        helpers2.py test_growth.py test_placements.py test_analytics.py
frontend/src/
├─ services/     growthService.js placementService.js analyticsService.js
├─ components/   CrudSection.jsx   ui/Badge.jsx
└─ pages/        student/GrowthProfile.jsx student/PlacementPortal.jsx
                 staff/PlacementManagement.jsx staff/AnalyticsDashboard.jsx   (shared by faculty + admin)
```

## 4. Database schema summary (new tables)
| Table | Notes |
|---|---|
| `growth_skill` | unique case-insensitive name; category; `is_active` |
| `growth_studentskill` | FK Student, Skill; level 1–4; unique (student, skill) |
| `growth_certification`, `growth_internship` | FK Student; `verification_status` PENDING/VERIFIED/REJECTED, verifier, note; date check constraints |
| `growth_studentproject` | FK Student; date check constraint |
| `placements_company` | unique case-insensitive name |
| `placements_placementdrive` | FK Company, optional FK Department, M2M `allowed_branches` → Part 1 `Branch` (empty = all); `package_lpa`, `min_cgpa`, `max_backlogs`, `deadline`, status DRAFT/OPEN/CLOSED |
| `placements_placementapplication` | FK Drive, Student; status APPLIED/SHORTLISTED/INTERVIEW/SELECTED/REJECTED; `eligibility_snapshot` JSON; unique (drive, student) |

### Business rules
* **Eligibility** (`placements.services.check_eligibility`) — every rule is reported with pass/fail + message: student ACTIVE, drive OPEN, before deadline, CGPA ≥ `min_cgpa` (latest Part 1 CGPA; no result fails unless min is 0), active backlogs ≤ `max_backlogs` (Part 1 `Backlog` rows with status ACTIVE), branch in `allowed_branches`, department match. **Re-checked server-side at apply time**; a snapshot is stored.
* **Status workflow:** APPLIED→SHORTLISTED/REJECTED; SHORTLISTED→INTERVIEW/REJECTED; INTERVIEW→SELECTED/REJECTED; SELECTED/REJECTED terminal. Bulk updates are all-or-nothing. Students are notified (`Placement update: …`).
* **Growth score (0–100)** = Σ weight × component ÷ Σ weights; defaults CGPA/trend 30, skills 25, projects 20, internships 15, certifications 10 (`GROWTH_SCORE_WEIGHTS`, targets in `GROWTH_TARGETS`). Academics = 0.7×(CGPA×10) + 0.3×trend (SGPA slope over last ≤4 semesters; +2/sem → 100, flat → 50). Skills = level points ÷ 12; projects ÷ 3; internships ÷ 2; certifications ÷ 3, each capped at 100. **Verified counts 1.0, pending 0.5, rejected 0**; editing a verified item resets it to pending.
* **Analytics privacy:** every group smaller than `RANKING_MIN_GROUP_SIZE` (default 3) is suppressed; no student identifiers anywhere; faculty are pinned to their own department, admins may filter by `?department=`. A student placed in several drives counts once, at their best package.
* **Data scope:** faculty see growth items / applications only for students in their actively assigned batches (same rule as Part 1).

## 5. API endpoints (`/api/v1/`)
| Endpoint | Methods |
|---|---|
| `/api/v1/growth/certifications/` | GET, POST |
| `/api/v1/growth/certifications/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/growth/certifications/{id}/verify/` | POST |
| `/api/v1/growth/internships/` | GET, POST |
| `/api/v1/growth/internships/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/growth/internships/{id}/verify/` | POST |
| `/api/v1/growth/my-skills/` | GET, POST |
| `/api/v1/growth/my-skills/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/growth/profile/` | GET |
| `/api/v1/growth/projects/` | GET, POST |
| `/api/v1/growth/projects/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/growth/score/` | GET |
| `/api/v1/growth/skills/` | GET, POST |
| `/api/v1/growth/skills/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/growth/students/{id}/profile/` | GET |
| `/api/v1/growth/students/{id}/score/` | GET |
| `/api/v1/growth/verifications/` | GET |
| `/api/v1/placements/applications/` | GET |
| `/api/v1/placements/applications/bulk-status/` | POST |
| `/api/v1/placements/applications/{id}/` | GET |
| `/api/v1/placements/companies/` | GET, POST |
| `/api/v1/placements/companies/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/placements/drives/` | GET, POST |
| `/api/v1/placements/drives/{id}/` | DELETE, GET, PATCH, PUT |
| `/api/v1/placements/drives/{id}/applicants/` | GET |
| `/api/v1/placements/drives/{id}/apply/` | POST |
| `/api/v1/placements/drives/{id}/eligibility/` | GET |
| `/api/v1/analytics/attendance-vs-cgpa/` | GET |
| `/api/v1/analytics/branches/` | GET |
| `/api/v1/analytics/cgpa-vs-placement/` | GET |
| `/api/v1/analytics/departments/` | GET |
| `/api/v1/analytics/overview/` | GET |
| `/api/v1/analytics/package-distribution/` | GET |
| `/api/v1/analytics/semester-trends/` | GET |

| Access | Rules |
|---|---|
| `growth/skills` | read: any user; write: faculty/admin |
| `growth/{my-skills,projects,certifications,internships}` | write: student (own only); read: student own, faculty/admin assigned students |
| `…/verify/`, `growth/verifications/` | faculty/admin, assigned students only |
| `growth/profile|score` | student; `growth/students/{id}/…` faculty/admin (assigned) |
| `placements/companies`, `drives` (write) | faculty/admin |
| `placements/drives` (read) | student: OPEN drives + own applications, with inline `eligibility`; staff: all |
| `drives/{id}/apply|eligibility` | student |
| `drives/{id}/applicants`, `applications/bulk-status` | faculty (assigned students' applications) / admin (all) |
| `analytics/*` | faculty (own department) / admin; students blocked |

## 6. Versions, environment, setup
Unchanged from Part 1 (Django 5.2 LTS, DRF 3.17, React 18, Vite 6, Tailwind 4, Recharts 2). No new Python or npm dependencies; no new env variables (`GROWTH_SCORE_WEIGHTS` / `GROWTH_TARGETS` live in `settings.py`).

**Apply Part 2 on top of Part 1 (Windows):**
```bat
cd backend
venv\Scripts\activate
python manage.py makemigrations growth placements analytics
python manage.py migrate
cd ..\frontend
npm install
```
Migrations are committed, so `makemigrations` should say "No changes detected".
**Seed data:** add skills (Django admin `/admin/` → Skills, or `POST /api/v1/growth/skills/` as faculty/admin) — the student UI picks from this catalog.

## 7. Tests — how to verify locally
```bat
cd backend
venv\Scripts\activate
python manage.py test                        :: all 116 tests (Part 1 + 2)
python manage.py test tests.test_growth tests.test_placements tests.test_analytics   :: Part 2 only (45)
python manage.py makemigrations --check --dry-run
python manage.py api_index                   :: prints the live endpoint table
cd ..\frontend
npm run build
```
| Module | Tests | Covers |
|---|---|---|
| test_growth | 12 | hand-checked score (82.5), verified/pending/rejected weighting, trend direction, configurable weights, bounds, skill/project/cert/internship CRUD + validation, verification flow + reset-on-edit, scoping |
| test_placements | 24 | every eligibility rule incl. cleared backlogs & boundaries, apply/duplicate/ineligible/deadline, status workflow & all-or-nothing bulk update, drive validation, **RBAC** (student, faculty scoped to assigned, unassigned faculty, admin, unauthenticated) |
| test_analytics | 9 | placement rate / best-package-per-student, suppression (k), correlation, bands, anonymous scatter points, semester + cohort trends, faculty department pinning |
**Actual (SQLite, build env):** `Ran 116 tests … OK`; line coverage 89 % overall; growth/placements/analytics services 96–98 %.
**Not run:** PostgreSQL; the React UI in a browser; frontend automated tests.

## 8. Known limitations / bugs
1. Faculty see only applicants from their *assigned batches*; a placement officer who is not assigned to those batches should be given the ADMIN role.
2. Analytics treat any non-DROPPED student as part of the placement universe (including DETAINED); adjust `analytics.services.universe` if policy differs.
3. Suppression hides small groups, so a tiny college may see mostly empty charts until `RANKING_MIN_GROUP_SIZE` is lowered (this also lowers privacy).
4. CGPA is assumed to be on a 10-point scale in the growth score (`CGPA×10`).
5. A drive's eligibility uses *current* data; the application stores a snapshot but does not re-check later.
6. Students cannot withdraw an application; there is no multi-round scheduling.
7. Sidebar hash anchors from Part 1 dashboards were replaced by page links (dashboard sections remain scrollable).
8. Frontend bundle ~730 kB (no code splitting). Browser dates use local time for drive deadlines (stored as UTC).
9. Same Part 1 caveats apply (PostgreSQL untested here, Django 6.x blocked by DRF compatibility).

## 9. Instructions for Part 3 (AI + production) without refactoring Parts 1–2
1. **New apps only:** `ai_engine` (AI), plus `reports` (PDF) and `messaging` (email outbox). Add to `INSTALLED_APPS`, mount in `campusiq/api_v1.py`.
2. **Read through services, not tables:** `academics.services.{transcript,student_cgpa,active_backlog_count}`, `attendance.services.{student_overall,percentage}`, `growth.services.growth_score`, `placements.services.{check_eligibility,bulk_student_metrics}`, `rankings.services.my_rankings`, `analytics.services`.
3. **Reuse permissions/scope:** `accounts.permissions.*`, `growth.permissions.IsFacultyOrAdmin`, `accounts.access.assigned_students_qs`. Anything shown to a student must be about that student only; anything aggregated must apply the k-anonymity threshold.
4. **Notifications:** create `audit.models.Notification` rows via `audit.services.notify`; hook email delivery with a `post_save` signal on `Notification` rather than editing Part 1/2 services. Notification titles currently used: `Semester N result published`, `Placement update: …`, `Marked absent`.
5. **Tests:** extend `tests/base.py` + `tests/helpers2.py`; keep all 116 tests green.
6. **Config:** new settings must be env-driven and documented in `.env.example`.
