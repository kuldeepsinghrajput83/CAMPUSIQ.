"""Server-side data-scope helpers shared by every app (single source of truth for 'who can see whom')."""


def faculty_assignments(user):
    from academics.models import FacultyAssignment

    return FacultyAssignment.objects.filter(faculty__user=user, is_active=True)


def assigned_students_qs(user):
    from accounts.models import Student

    qs = Student.objects.select_related("user", "department", "branch", "course", "batch")
    if user.role == "ADMIN":
        return qs
    if user.role == "FACULTY":
        return qs.filter(batch_id__in=faculty_assignments(user).values("batch_id"))
    if user.role == "STUDENT":
        return qs.filter(user=user)
    return qs.none()


def faculty_assigned_to(user, subject_id=None, batch_id=None):
    qs = faculty_assignments(user)
    if subject_id is not None:
        qs = qs.filter(subject_id=subject_id)
    if batch_id is not None:
        qs = qs.filter(batch_id=batch_id)
    return qs.exists()
