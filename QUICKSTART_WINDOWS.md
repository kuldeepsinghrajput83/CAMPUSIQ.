# CAMPUSIQ — IIST Edition (Final Premium Build)

Complete merged **Parts 1–3B** project pre-loaded with all **1,976 IIST Indore (Code: 0818)** students from both **2024–2028 (V Sem)** and **2025–2029 (II Sem)** batches across all 9 branches, upgraded with a modern premium UI/UX.

## Fast 2-Command Setup (Windows / VS Code)

1. Extract this ZIP into a **fresh folder** (e.g., `C:\Users\kulde\Desktop\CAMPUSIQ_IIST`).
2. Open the **`CAMPUSIQ`** folder in VS Code, open the terminal (`Ctrl + ~`), and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

3. Start both Backend & Frontend servers:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_windows.ps1
```

4. Your browser will open **`http://localhost:5173/login`**.

---

## Login Credentials (Common Starting Password: `Campus@123`)

| Portal Tab | Username / ID | Password | What You See |
|---|---|---|---|
| **Student** | Any Enrollment No. from 2024–2028 or 2025–2029 (e.g. `0818CL241105`, `0818CS241001`, `0818CS251001`) | `Campus@123` | Student's exact Full Name, Enrollment No., Branch, Batch, Semester, AI Insights, Placements & Transcript PDF |
| **Faculty** | `FAC001` (CSE & AIML) or `FAC_CSE`, `FAC_AIML`, `FAC_IT`, `FAC_DS`, `FAC_EC`, `FAC_ECS`, `FAC_RAI`, `FAC_ME`, `FAC_CE` | `Campus@123` | Assigned batch rosters, attendance & marks entry, growth verification, department analytics |
| **Admin** | `admin` | `Campus@123` | All 1,976 students across 9 branches & 18 batches, rankings, placements, AI training & audit logs |

* Case-insensitive enrollment login works (`0818CL241105` or `0818cl241105`).
* Want to change the default password before seeding? Run:
  `python manage.py seed_iist --password YourCustomPassword`
* Want to also include the 25 extra/lateral unnamed enrollments from the seating plan? Run:
  `python manage.py seed_iist --include-extra`

---

## Switching from SQLite to PostgreSQL 19 (Optional)

By default `backend\.env` uses `DB_ENGINE=sqlite` so everything runs immediately with zero setup errors. To switch to PostgreSQL 19:
1. Create DB: `& "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -c "CREATE DATABASE campusiq;"`
2. Open `backend\.env`, comment out `DB_ENGINE=sqlite`, uncomment the `DB_ENGINE=postgres` lines, and set your `DB_PASSWORD`.
3. Re-run `python manage.py migrate` and `python manage.py seed_iist`.
