from rest_framework import serializers

from accounts.models import Student

from .models import (
    Assessment, Backlog, Batch, Branch, Course, Department, FacultyAssignment, GradingRule, Semester, StudentEnrollment,
    Subject,
)


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = "__all__"


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = "__all__"


class CourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = "__all__"


class BatchSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        course = attrs.get("course", getattr(self.instance, "course", None))
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        if course and branch and course.department_id != branch.department_id:
            raise serializers.ValidationError({"branch": "Branch and course belong to different departments."})
        return attrs

    class Meta:
        model = Batch
        fields = "__all__"


class SemesterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Semester
        fields = "__all__"


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = "__all__"


class GradingRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = GradingRule
        fields = "__all__"
        read_only_fields = ["created_at"]


class FacultyAssignmentSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    batch_name = serializers.CharField(source="batch.name", read_only=True)
    faculty_name = serializers.CharField(source="faculty.full_name", read_only=True)

    def validate(self, attrs):
        subject = attrs.get("subject", getattr(self.instance, "subject", None))
        batch = attrs.get("batch", getattr(self.instance, "batch", None))
        if subject.semester.course_id != batch.course_id:
            raise serializers.ValidationError({"subject": "Subject does not belong to the batch's course."})
        if subject.branch_id and subject.branch_id != batch.branch_id:
            raise serializers.ValidationError({"subject": "Subject is for a different branch."})
        return attrs

    class Meta:
        model = FacultyAssignment
        fields = ["id", "faculty", "faculty_name", "subject", "subject_code", "subject_name", "batch", "batch_name",
                  "academic_year", "is_active"]


class EnrollmentSerializer(serializers.ModelSerializer):
    enrollment_no = serializers.CharField(source="student.enrollment_no", read_only=True)
    subject_code = serializers.CharField(source="subject.code", read_only=True)

    class Meta:
        model = StudentEnrollment
        fields = ["id", "student", "enrollment_no", "subject", "subject_code", "academic_year", "attempt", "status"]

    def validate(self, attrs):
        student, subject = attrs["student"], attrs["subject"]
        if subject.semester.course_id != student.course_id:
            raise serializers.ValidationError({"subject": "Subject does not belong to the student's course."})
        if subject.branch_id and subject.branch_id != student.branch_id:
            raise serializers.ValidationError({"subject": "Subject is for a different branch."})
        return attrs


class BulkEnrollSerializer(serializers.Serializer):
    batch = serializers.PrimaryKeyRelatedField(queryset=Batch.objects.all())
    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.select_related("semester"))
    academic_year = serializers.RegexField(r"^\d{4}-\d{2}$")


class AssessmentSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="subject.code", read_only=True)

    class Meta:
        model = Assessment
        fields = ["id", "subject", "subject_code", "batch", "name", "assessment_type", "max_marks", "academic_year", "held_on"]

    def validate(self, attrs):
        subject = attrs.get("subject", getattr(self.instance, "subject", None))
        batch = attrs.get("batch", getattr(self.instance, "batch", None))
        if subject.semester.course_id != batch.course_id:
            raise serializers.ValidationError({"subject": "Subject does not belong to the batch's course."})
        return attrs


class ResultEntrySerializer(serializers.Serializer):
    student = serializers.IntegerField(min_value=1)
    marks_obtained = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0, required=False, default=0)
    is_absent = serializers.BooleanField(required=False, default=False)


class BulkResultSerializer(serializers.Serializer):
    assessment = serializers.PrimaryKeyRelatedField(queryset=Assessment.objects.select_related("subject__semester", "batch"))
    entries = ResultEntrySerializer(many=True, allow_empty=False)


class ComputeSerializer(serializers.Serializer):
    semester = serializers.PrimaryKeyRelatedField(queryset=Semester.objects.all())
    batch = serializers.PrimaryKeyRelatedField(queryset=Batch.objects.all(), required=False)
    student = serializers.PrimaryKeyRelatedField(queryset=Student.objects.all(), required=False)

    def validate(self, attrs):
        if not attrs.get("batch") and not attrs.get("student"):
            raise serializers.ValidationError("Provide batch or student.")
        return attrs
