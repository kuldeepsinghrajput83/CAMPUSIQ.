"""Aggregated placement/academic analytics. Every group smaller than RANKING_MIN_GROUP_SIZE is suppressed (k-anonymity)."""
import math
import statistics

from django.conf import settings
from django.db.models import Count, Max, Q

from academics.models import SemesterResult
from accounts.models import Student
from attendance.models import AttendanceRecord
from attendance.services import percentage
from placements.models import ApplicationStatus, DriveStatus, PlacementApplication, PlacementDrive

CGPA_BANDS = [(0, 6, "< 6"), (6, 7, "6–7"), (7, 8, "7–8"), (8, 9, "8–9"), (9, 10.01, "9–10")]
ATT_BANDS = [(0, 60, "< 60%"), (60, 75, "60–75%"), (75, 90, "75–90%"), (90, 100.01, "90–100%")]
PKG_BANDS = [(0, 4, "< 4 LPA"), (4, 6, "4–6"), (6, 8, "6–8"), (8, 10, "8–10"), (10, 15, "10–15"), (15, 10**6, "15+")]


def k():
    return max(1, settings.RANKING_MIN_GROUP_SIZE)


def universe(department_id=None):
    qs = Student.objects.exclude(status="DROPPED")
    return qs.filter(department_id=department_id) if department_id else qs


def latest_cgpa(student_ids):
    out = {}
    for sid, cg in SemesterResult.objects.filter(student_id__in=student_ids).order_by("semester__number").values_list("student_id", "cgpa"):
        out[sid] = float(cg)
    return out


def placed_packages(student_ids):
    rows = (PlacementApplication.objects.filter(status=ApplicationStatus.SELECTED, student_id__in=student_ids)
            .values("student_id").annotate(pkg=Max("drive__package_lpa")))
    return {r["student_id"]: float(r["pkg"]) for r in rows}


def applicants(student_ids):
    return set(PlacementApplication.objects.filter(student_id__in=student_ids).values_list("student_id", flat=True).distinct())


def pearson(xs, ys):
    n = len(xs)
    if n < max(3, k()):
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy), 3)


def _band(value, bands):
    for lo, hi, label in bands:
        if lo <= value < hi:
            return label
    return bands[-1][2]


def _pct(a, b):
    return round(a * 100 / b, 1) if b else None


def _placement_row(label, ids, packages, applied):
    n = len(ids)
    placed = [i for i in ids if i in packages]
    row = {"label": label, "students": n, "applicants": len([i for i in ids if i in applied]), "placed": len(placed)}
    if n < k():
        return {"label": label, "students": n, "suppressed": True}
    row["placement_rate"] = _pct(len(placed), n)
    if len(placed) >= k():
        pk = [packages[i] for i in placed]
        row.update(avg_package=round(sum(pk) / len(pk), 2), median_package=round(statistics.median(pk), 2), highest_package=round(max(pk), 2))
    else:
        row.update(avg_package=None, median_package=None, highest_package=None)
    row["suppressed"] = False
    return row


def department_stats(department_id=None):
    students = list(universe(department_id).values("id", "department_id", "department__name"))
    ids = [s["id"] for s in students]
    pk, ap = placed_packages(ids), applicants(ids)
    groups = {}
    for s in students:
        groups.setdefault((s["department_id"], s["department__name"]), []).append(s["id"])
    return [{"department_id": d, **_placement_row(name, g, pk, ap)} for (d, name), g in sorted(groups.items(), key=lambda x: x[0][1])]


def branch_stats(department_id=None):
    students = list(universe(department_id).values("id", "branch_id", "branch__name"))
    ids = [s["id"] for s in students]
    pk, ap = placed_packages(ids), applicants(ids)
    groups = {}
    for s in students:
        groups.setdefault((s["branch_id"], s["branch__name"]), []).append(s["id"])
    return [{"branch_id": b, **_placement_row(name, g, pk, ap)} for (b, name), g in sorted(groups.items(), key=lambda x: x[0][1])]


def package_distribution(department_id=None):
    ids = list(universe(department_id).values_list("id", flat=True))
    pk = list(placed_packages(ids).values())
    if len(pk) < k():
        return {"suppressed": True, "placed": len(pk), "buckets": []}
    return {"suppressed": False, "placed": len(pk), "average": round(sum(pk) / len(pk), 2), "median": round(statistics.median(pk), 2),
            "buckets": [{"label": lbl, "count": sum(1 for p in pk if lo <= p < hi)} for lo, hi, lbl in PKG_BANDS]}


def cgpa_vs_placement(department_id=None):
    ids = list(universe(department_id).values_list("id", flat=True))
    cg, pk, ap = latest_cgpa(ids), placed_packages(ids), applicants(ids)
    buckets = {lbl: [] for _, _, lbl in CGPA_BANDS}
    for sid, c in cg.items():
        buckets[_band(c, CGPA_BANDS)].append(sid)
    out = []
    for _, _, lbl in CGPA_BANDS:
        g = buckets[lbl]
        if len(g) < k():
            out.append({"band": lbl, "students": len(g), "suppressed": True})
            continue
        placed = sum(1 for i in g if i in pk)
        applied = sum(1 for i in g if i in ap)
        out.append({"band": lbl, "students": len(g), "applied": applied, "placed": placed, "selection_rate": _pct(placed, len(g)),
                    "selection_rate_of_applicants": _pct(placed, applied), "suppressed": False})
    xs = list(cg.values())
    ys = [1.0 if sid in pk else 0.0 for sid in cg]
    return {"bands": out, "correlation": pearson(xs, ys), "n": len(xs),
            "note": "Point-biserial correlation between CGPA and being placed; null when the sample is too small or has no variance."}


def attendance_vs_cgpa(department_id=None):
    ids = list(universe(department_id).values_list("id", flat=True))
    cg = latest_cgpa(ids)
    rows = (AttendanceRecord.objects.filter(student_id__in=ids).values("student_id")
            .annotate(p=Count("id", filter=Q(status="PRESENT")), a=Count("id", filter=Q(status="ABSENT")), l=Count("id", filter=Q(status="APPROVED_LEAVE"))))
    att = {}
    for r in rows:
        pct = percentage(r["p"], r["a"], r["l"])
        if pct is not None and r["student_id"] in cg:
            att[r["student_id"]] = pct
    buckets = {lbl: [] for _, _, lbl in ATT_BANDS}
    for sid, a in att.items():
        buckets[_band(a, ATT_BANDS)].append(cg[sid])
    bands = [({"band": lbl, "students": len(v), "suppressed": True} if len(v) < k() else
              {"band": lbl, "students": len(v), "avg_cgpa": round(sum(v) / len(v), 2), "suppressed": False})
             for _, _, lbl in ATT_BANDS for v in [buckets[lbl]]]
    pairs = sorted((round(a, 1), round(cg[s], 2)) for s, a in att.items())  # no identifiers; sorted to avoid positional leakage
    return {"bands": bands, "correlation": pearson([p[0] for p in pairs], [p[1] for p in pairs]), "n": len(pairs),
            "points": [{"attendance": a, "cgpa": c} for a, c in pairs[:500]] if len(pairs) >= k() else []}


def semester_trends(department_id=None):
    ids = set(universe(department_id).values_list("id", flat=True))
    rows = list(SemesterResult.objects.filter(student_id__in=ids).values("semester__number", "student__batch__admission_year", "sgpa", "outcome", "backlog_count"))
    by_sem, by_cohort = {}, {}
    for r in rows:
        by_sem.setdefault(r["semester__number"], []).append(r)
        by_cohort.setdefault((r["student__batch__admission_year"], r["semester__number"]), []).append(float(r["sgpa"]))
    semesters = []
    prev = None
    for num in sorted(by_sem):
        g = by_sem[num]
        if len(g) < k():
            semesters.append({"semester": num, "students": len(g), "suppressed": True})
            prev = None
            continue
        avg = sum(float(x["sgpa"]) for x in g) / len(g)
        semesters.append({"semester": num, "students": len(g), "avg_sgpa": round(avg, 2),
                          "delta_vs_previous": round(avg - prev, 2) if prev is not None else None,
                          "pass_rate": _pct(sum(1 for x in g if x["outcome"] == "PASS"), len(g)),
                          "avg_backlogs": round(sum(x["backlog_count"] for x in g) / len(g), 2), "suppressed": False})
        prev = avg
    cohorts = {}
    for (year, sem), v in sorted(by_cohort.items()):
        cohorts.setdefault(year, []).append({"semester": sem, "students": len(v), "suppressed": len(v) < k(),
                                             "avg_sgpa": round(sum(v) / len(v), 2) if len(v) >= k() else None})
    return {"semesters": semesters, "cohorts": [{"admission_year": y, "series": s} for y, s in sorted(cohorts.items())]}


def overview(department_id=None):
    students = universe(department_id)
    ids = list(students.values_list("id", flat=True))
    pk = placed_packages(ids)
    drives = PlacementDrive.objects.all()
    n = len(ids)
    return {
        "students": n, "placed": len(pk) if n >= k() else None,
        "placement_rate": _pct(len(pk), n) if n >= k() else None,
        "average_package": round(sum(pk.values()) / len(pk), 2) if len(pk) >= k() else None,
        "open_drives": drives.filter(status=DriveStatus.OPEN).count(),
        "applications": PlacementApplication.objects.filter(student_id__in=ids).count(),
        "min_group_size": k(),
    }
