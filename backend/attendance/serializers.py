from rest_framework import serializers

from academics.models import Batch, Subject

from .models import AttendanceCorrection, AttendanceStatus, ClassSession


class RecordInputSerializer(serializers.Serializer):
    student = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=AttendanceStatus.choices)


class SessionCreateSerializer(serializers.Serializer):
    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all())
    batch = serializers.PrimaryKeyRelatedField(queryset=Batch.objects.all())
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField(required=False, allow_null=True, default=None)
    topic = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    records = RecordInputSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        if attrs["end_time"] and attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError({"end_time": "Must be after start_time."})
        return attrs


class SessionRecordsUpdateSerializer(serializers.Serializer):
    records = RecordInputSerializer(many=True, allow_empty=False)


class ClassSessionSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    batch_name = serializers.CharField(source="batch.name", read_only=True)
    faculty_name = serializers.CharField(source="faculty.full_name", read_only=True)
    present_count = serializers.IntegerField(read_only=True, default=None)
    total_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = ClassSession
        fields = ["id", "subject", "subject_code", "batch", "batch_name", "faculty_name", "date", "start_time",
                  "end_time", "topic", "present_count", "total_count"]


class CorrectionCreateSerializer(serializers.Serializer):
    record = serializers.IntegerField(min_value=1)
    requested_status = serializers.ChoiceField(choices=AttendanceStatus.choices)
    reason = serializers.CharField(min_length=10, max_length=500)


class CorrectionReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["APPROVE", "REJECT"])
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class CorrectionSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="record.session.subject.code", read_only=True)
    date = serializers.DateField(source="record.session.date", read_only=True)
    current_status = serializers.CharField(source="record.status", read_only=True)
    enrollment_no = serializers.CharField(source="requested_by.enrollment_no", read_only=True)
    student_name = serializers.CharField(source="requested_by.full_name", read_only=True)

    class Meta:
        model = AttendanceCorrection
        fields = ["id", "record", "subject_code", "date", "current_status", "requested_status", "reason", "status",
                  "enrollment_no", "student_name", "review_note", "reviewed_at", "created_at"]
