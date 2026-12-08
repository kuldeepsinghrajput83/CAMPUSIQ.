# CAMPUSIQ — Part 1 Handover (Phases 1A–1D)

## 1. Overview & status
CampusIQ is a role-based campus academics platform (STUDENT / FACULTY / ADMIN): authentication, academic engine
(configurable SGPA/CGPA), attendance, privacy-preserving rankings, dashboards.

| Area | Status |
|---|---|
| Backend (Django + DRF + SimpleJWT) | Complete for Part 1 scope |
| Frontend (React + Vite + Tailwind v4) | Complete for Part 1 scope; **production build verified**, not browser-tested |
| Automated tests | 71 tests, all passing **on SQLite** in the build environment |
| PostgreSQL | Configured and migrations are DB-agnostic, but **not executed against PostgreSQL here** (no server available) — verify locally |

## 2. Completed vs incomplete
**Completed:** all models (+`Branch`, `RankingRun`, `RankHistory`), auth (login/refresh/logout/password change/me),
RBAC (`IsStudent`, `IsFaculty`, `IsAdmin`, `IsAssignedFaculty`), student/faculty CRUD (soft delete), CSV bulk import with
row-level error report + dry run, marks entry, SGPA/CGPA from `GradingRule`, backlogs, attendance sessions/corrections/
aggregations, College/Branch/Year/Semester ranking with tie handling + history, three dashboards, notifications, audit log.

**Not built (by design / out of scope):** Part 2 features; email/SMS delivery; scheduled (cron) ranking runs; password-reset
by email; rate limiting beyond login; Docker/CI; Django-admin customisation beyond registration; frontend CRUD screens for
departments/branches/subjects/assignments/enrollments/grading rules (use Django admin or the REST API); frontend unit/e2e tests.

## 3. Folder structure
```
CAMPUSIQ/
├─ CAMPUSIQ_PART1_HANDOVER.md
├─ backend/
│  ├─ manage.py  requirements.txt  .env.example
│  ├─ campusiq/   settings.py urls.py api_v1.py dashboard.py exceptions.py pagination.py utils.py wsgi.py asgi.py
│  ├─ accounts/   models.py access.py permissions.py serializers.py services.py views.py auth_urls.py student_urls.py faculty_urls.py admin.py migrations/
│  ├─ academics/  models.py services.py serializers.py views.py urls.py admin.py migrations/
│  ├─ attendance/ models.py services.py serializers.py views.py urls.py admin.py migrations/
│  ├─ rankings/   models.py services.py views.py urls.py admin.py migrations/
│  ├─ audit/      models.py services.py serializers.py views.py urls.py admin.py migrations/
│  └─ tests/      base.py test_auth.py test_rbac.py test_grading.py test_attendance.py test_rankings.py test_import.py test_people.py
└─ frontend/
   ├─ package.json vite.config.js index.html .env.example
   └─ src/
      ├─ main.jsx App.jsx index.css
      ├─ services/   api.js authService.js studentService.js facultyService.js adminService.js notificationService.js
      ├─ context/    AuthContext.jsx
      ├─ routes/     ProtectedRoute.jsx
      ├─ layouts/    AppLayout.jsx StudentLayout.jsx FacultyLayout.jsx AdminLayout.jsx
      ├─ components/ NotificationBell.jsx ChangePasswordModal.jsx
      │  └─ ui/      StatCard DataTable LoadingState ErrorState EmptyState ModalForm (.jsx)
      ├─ hooks/useAsync.js   utils/errors.js
      └─ pages/      Login.jsx  student/StudentDashboard.jsx  faculty/FacultyDashboard.jsx  admin/AdminDashboard.jsx
```
Business logic lives in each app's `services.py`; views only validate, authorise and serialise.

## 4. Database schema summary
| App | Table (model) | Key constraints / indexes |
|---|---|---|
| accounts | `User` (role) | unique case-insensitive email; idx (role,is_active) |
| accounts | `Student` | unique `enrollment_no`; FKs dept/branch/course/batch; check semester 1–12; idx (branch,status),(batch,status),(dept,status) |
| accounts | `Faculty` | unique `employee_id`; FK dept |
| academics | `Department`, `Branch`, `Course`, `Batch`, `Semester` | unique codes; unique (course,branch,admission_year); unique (course,number) |
| academics | `Subject` | unique (code,semester); credits; internal/external max & pass marks; check pass ≤ max |
| academics | `GradingRule` | JSON `bands` [{min_percent,grade,points}], pass %, fail grade/points, `cgpa_method`, decimals; one active rule per course + one global |
| academics | `FacultyAssignment` | unique (faculty,subject,batch,academic_year) |
| academics | `StudentEnrollment` | unique (student,subject,attempt) — attempts model re-takes |
| academics | `Assessment` / `Result` | unique (subject,batch,name,year) / unique (enrollment,assessment); marks ≥ 0 |
| academics | `SemesterResult` | unique (student,semester); sgpa, cumulative cgpa, credits, credit_points |
| academics | `Backlog` | unique (student,subject); ACTIVE/CLEARED |
| attendance | `ClassSession` | unique (subject,batch,date,start_time) |
| attendance | `AttendanceRecord` | unique (session,student); PRESENT/ABSENT/APPROVED_LEAVE |
| attendance | `AttendanceCorrection` | partial unique: one PENDING per record |
| rankings | `RankingRun`, `RankHistory` | scope COLLEGE/BRANCH/YEAR/SEMESTER; `is_current`; idx (scope,scope_key,is_current,rank) |
| audit | `AuditLog`, `Notification` | idx (entity), (recipient,is_read,-created_at) |

### Business rules (all in services)
* **Subject result:** internal = sum of INTERNAL assessments capped at subject internal max; external likewise. Pass requires
  external absent = false, component pass marks met, and total % ≥ `GradingRule.pass_percentage`. Grade/points come from `bands`.
* **SGPA** = Σ(points × credits) / Σ credits (failed subject uses `fail_grade_points`). Uses the latest attempt per subject.
* **CGPA** (cumulative per semester): `CREDIT_WEIGHTED` (Σ credit points / Σ credits) or `AVERAGE_OF_SGPA`, per rule.
* A semester result is persisted only when **every** enrolled subject has internal+external marks; otherwise it stays unpublished.
  Marks entry recomputes affected students automatically; admin can force via `semester-results/compute/` (needed after editing a rule).
* **Attendance %** = present ÷ (present + absent); approved leave excluded (set `ATTENDANCE_LEAVE_COUNTS_AS_PRESENT=true` to count it as present).
* **Ranking:** competition ranking (1,2,2,4); percentile = % of group strictly below. College/Branch/Year (year of study = ⌈semester/2⌉) use latest CGPA; Semester scope uses SGPA. Only ACTIVE students.
* **Privacy:** students only reach `/rankings/me/`, `/rankings/me/history/`, `/dashboard/student/`. They get their own rank/score + group size,
  percentile and group average. Group average is hidden when cohort < `RANKING_MIN_GROUP_SIZE` (default 3). Individual leaderboard is admin-only.

## 5. API endpoints (`/api/v1/`)
Auth: `Bearer <access>`. Lists are paginated (`?page=&page_size=`).

| Endpoint | Methods | Who |
|---|---|---|
| `auth/login/` | POST | public (throttled; optional `role`) |
| `auth/refresh/` | POST | public (rotating, blacklists old) |
| `auth/logout/` | POST | authenticated |
| `auth/password/change/` | POST | authenticated (revokes all refresh tokens) |
| `auth/me/` | GET, PATCH | authenticated |
| `students/` | GET, POST | GET admin/assigned faculty; POST admin |
| `students/{id}/` | GET, PUT, PATCH, DELETE | GET admin/assigned faculty; write admin (DELETE = soft) |
| `students/me/` | GET | student |
| `students/import/` | POST (multipart `file`, `dry_run`) | admin |
| `faculty/`, `faculty/{id}/` | GET, POST / GET, PUT, PATCH, DELETE | admin |
| `faculty/me/`, `faculty/me/students/` | GET | faculty |
| `academics/{departments,branches,courses,batches,semesters,subjects,grading-rules}/` (+`{id}/`) | GET, POST / GET, PUT, PATCH, DELETE | read: any user; write: admin |
| `academics/assignments/` (+`{id}/`) | GET, POST / GET, PUT, PATCH, DELETE | read: admin/own faculty; write: admin |
| `academics/assignments/{id}/students/` | GET (`?assessment=`) | assigned faculty/admin |
| `academics/enrollments/`, `{id}/`, `bulk/` | GET, POST / DELETE / POST | admin |
| `academics/assessments/` (+`{id}/`) | GET, POST / GET, PUT, PATCH, DELETE | assigned faculty/admin |
| `academics/results/bulk/` | POST | assigned faculty/admin |
| `academics/me/results/`, `academics/me/backlogs/` | GET | student (own only) |
| `academics/students/{id}/transcript/`, `academics/backlogs/` | GET | assigned faculty/admin |
| `academics/semester-results/compute/` | POST | admin |
| `attendance/sessions/` (+`{id}/`, `{id}/records/`) | GET, POST / GET / PATCH | create: faculty; read/patch: assigned faculty (admin read/patch) |
| `attendance/corrections/` | GET, POST | GET all roles (scoped); POST student |
| `attendance/corrections/{id}/review/` | POST | assigned faculty/admin |
| `attendance/me/{summary,monthly,daily,records}/` | GET | student |
| `attendance/reports/subject/`, `reports/student/{id}/` | GET | assigned faculty/admin |
| `attendance/reports/overview/` | GET | admin |
| `rankings/me/`, `rankings/me/history/` | GET | student |
| `rankings/leaderboard/`, `rankings/runs/` | GET | admin |
| `rankings/recompute/` | POST | admin |
| `dashboard/student/`, `dashboard/faculty/`, `dashboard/admin/` | GET | matching role |
| `notifications/`, `notifications/read-all/`, `notifications/{id}/read/` | GET / POST / POST | authenticated (own) |
| `audit/logs/` | GET | admin |

## 6. Versions, environment, Windows setup
Python 3.12, **Django 5.2 LTS** (pinned `>=5.2,<5.3`: DRF 3.17 failed to import on Django 6.1.3 in testing — `cc_delim_re`),
DRF 3.17, SimpleJWT 5.5, psycopg 3, Node 22, React 18, Vite 6, Tailwind 4, Recharts 2.

`backend/.env` (copy `.env.example`; no secrets committed):
`DJANGO_SECRET_KEY, DJANGO_DEBUG, DJANGO_ALLOWED_HOSTS, CORS_ALLOWED_ORIGINS, DB_ENGINE (postgres|sqlite), DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, LOGIN_THROTTLE_RATE, ATTENDANCE_LOW_THRESHOLD, ATTENDANCE_LEAVE_COUNTS_AS_PRESENT, ATTENDANCE_CORRECTION_WINDOW_DAYS, RANKING_MIN_GROUP_SIZE, ACADEMIC_SUPPORT_SGPA_THRESHOLD`
`frontend/.env`: `VITE_API_BASE_URL=http://localhost:8000/api/v1`

```bat
:: --- PostgreSQL (once) ---
psql -U postgres -c "CREATE DATABASE campusiq;"

:: --- Backend ---
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
:: edit .env: set DJANGO_SECRET_KEY and DB_PASSWORD
python manage.py makemigrations accounts academics attendance rankings audit
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

:: --- Frontend (new terminal) ---
cd frontend
copy .env.example .env
npm install
npm run dev
```
Migrations are already committed, so `makemigrations` should report "No changes detected". `createsuperuser` makes an ADMIN.

**First-run data order** (Django admin at `/admin/` or the API): Department → Branch → Course → Batch → Semesters → Subjects →
**GradingRule** (required; bands e.g. `[{"min_percent":90,"grade":"O","points":10}, …]`) → Faculty → FacultyAssignment →
Students (single or CSV) → `enrollments/bulk/`.

## 7. Tests
```bat
cd backend
venv\Scripts\activate
python manage.py test                      :: all 71 tests
python manage.py test tests.test_rankings  :: one module
set DB_ENGINE=postgres && python manage.py test   :: run against PostgreSQL (needs CREATEDB rights)
```
| Module | Tests | Covers |
|---|---|---|
| test_auth | 14 | login all roles, role mismatch, inactive, hashing, refresh rotation/blacklist, logout, password change, /me, throttle |
| test_rbac | 10 | 401s, student blocked from admin/faculty routes & others' data, faculty scoped to assigned students/marks |
| test_grading | 13 | SGPA/CGPA maths, config-driven grading, both CGPA methods, backlogs create/clear, absent, pass marks, validation |
| test_attendance | 12 | % maths (leave rules), aggregations, session validation, correction approve/reject/rules, alerts |
| test_rankings | 10 | tie ranks, all scopes, history, privacy (no other student's data in responses), k-anonymity, admin-only |
| test_import | 8 | success + hashing + login, row-level errors, dry run, file limits, admin-only, audit |
| test_people | 4 | student/faculty CRUD, validation, protected deletes |

**Actual result (build environment, SQLite):** `Ran 71 tests … OK`; line coverage **88 %** (services 92–99 %; `academics/views.py` 64 % and
`accounts/views.py` 68 % are the weakest — mostly reference-data CRUD and error branches).
**Not run:** PostgreSQL, the React UI in a browser, any frontend automated tests.

## 8. Known limitations / bugs
1. **PostgreSQL untested here.** Partial unique indexes and check constraints are standard, but run the suite on Postgres before relying on it.
2. **Django 6.x blocked** by DRF compatibility at time of build; revisit when DRF releases support.
3. Access tokens stay valid up to 15 min after logout/password change (refresh tokens are revoked immediately).
4. `must_change_password` is stored and returned but the frontend does not force a change screen yet.
5. CSV import returns generated temporary passwords once in the API response (frontend offers a CSV download); no email delivery.
6. Backlog re-attempts: re-take students must be enrolled with `attempt=2` and still belong to the batch the faculty is assigned to; cross-batch re-takes are unsupported.
7. Changing a `GradingRule` does not auto-recompute stored results — call `semester-results/compute/` per semester/batch.
8. Rankings are batch-computed on demand (no scheduler); student views show the last run.
9. Faculty "assigned students" = students in any batch they are actively assigned to (not subject-enrolment specific).
10. Frontend uses hash-anchor navigation (one page per role); `dist` bundle ~680 kB (no code splitting). Dates use browser/UTC (`today()`) while the server uses Asia/Kolkata — near midnight a "today" attendance date could be rejected as future.
11. Tables on the frontend filter/paginate client-side (faculty students capped at 200 per fetch).

## 9. Starting PART 2 (Growth, Placement & Analytics) without refactoring Part 1
1. Create new apps only: `python manage.py startapp growth`, `placements`, `analytics` (add to `INSTALLED_APPS`; mount in `campusiq/api_v1.py` as `path("growth/", …)` etc.). Do not edit Part 1 models.
2. Reference Part 1 via FKs/strings only (`"accounts.Student"`, `"academics.Subject"`); add new tables with their own migrations.
3. Reuse, don't copy: `accounts.permissions` (`IsStudent/IsFaculty/IsAdmin/IsAssignedFaculty`), `accounts.access.assigned_students_qs`,
   `audit.services.log_action/notify`, `campusiq.pagination/utils/exceptions`. Keep logic in each app's `services.py`.
4. Read Part 1 data through its services (`academics.services.transcript/student_cgpa`, `attendance.services.student_overall`,
   `rankings.services.my_rankings`) so analytics inherit the same grading rules and privacy guarantees. Any student-facing benchmark must go through
   the k-anonymity rule (`RANKING_MIN_GROUP_SIZE`); never expose another student's individual rank/marks.
5. Frontend: add routes/pages in `src/pages/<feature>/`, API calls in `src/services/<feature>Service.js`, nav items in the existing `*Layout.jsx` `NAV` arrays, reuse `components/ui/*`.
6. Add tests in `backend/tests/test_<feature>_*.py` extending `tests/base.py` (`make_world`, `make_student`, `enroll`), and run the full suite (71 tests) before merging.
7. Add new settings as env-driven values in `settings.py` + `.env.example`.
