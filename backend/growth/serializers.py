from rest_framework import serializers

from .models import Certification, Internship, Skill, StudentProject, StudentSkill, VerificationStatus


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ["id", "name", "category", "is_active"]

    def validate_name(self, v):
        v = v.strip()
        qs = Skill.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Skill already exists.")
        return v


class StudentSkillSerializer(serializers.ModelSerializer):
    skill_name = serializers.CharField(source="skill.name", read_only=True)
    category = serializers.CharField(source="skill.category", read_only=True)
    level_label = serializers.CharField(source="get_level_display", read_only=True)

    class Meta:
        model = StudentSkill
        fields = ["id", "skill", "skill_name", "category", "level", "level_label"]

    def validate_skill(self, skill):
        if not skill.is_active:
            raise serializers.ValidationError("This skill is not available.")
        student = self.context["request"].user.student_profile
        qs = StudentSkill.objects.filter(student=student, skill=skill)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("You already added this skill.")
        return skill


class _VerifiableSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    enrollment_no = serializers.CharField(source="student.enrollment_no", read_only=True)
    RESET_FIELDS = ()
    READ_ONLY = ["verification_status", "verified_at", "review_note", "student_name", "enrollment_no"]

    def update(self, instance, validated):
        changed = any(f in validated and validated[f] != getattr(instance, f) for f in self.RESET_FIELDS)
        if changed and instance.verification_status != VerificationStatus.PENDING:
            instance.verification_status = VerificationStatus.PENDING  # edited evidence must be re-verified
            instance.verified_by = instance.verified_at = None
            instance.review_note = ""
        return super().update(instance, validated)


class CertificationSerializer(_VerifiableSerializer):
    RESET_FIELDS = ("title", "issuer", "issued_on", "credential_id", "credential_url")

    class Meta:
        model = Certification
        fields = ["id", "title", "issuer", "issued_on", "expires_on", "credential_id", "credential_url",
                  "verification_status", "verified_at", "review_note", "student_name", "enrollment_no"]
        read_only_fields = _VerifiableSerializer.READ_ONLY

    def validate(self, a):
        issued = a.get("issued_on", getattr(self.instance, "issued_on", None))
        exp = a.get("expires_on", getattr(self.instance, "expires_on", None))
        if exp and issued and exp < issued:
            raise serializers.ValidationError({"expires_on": "Must be on or after the issue date."})
        return a


class InternshipSerializer(_VerifiableSerializer):
    RESET_FIELDS = ("company_name", "role", "start_date", "end_date", "certificate_url")

    class Meta:
        model = Internship
        fields = ["id", "company_name", "role", "start_date", "end_date", "description", "certificate_url",
                  "verification_status", "verified_at", "review_note", "student_name", "enrollment_no"]
        read_only_fields = _VerifiableSerializer.READ_ONLY

    def validate(self, a):
        s = a.get("start_date", getattr(self.instance, "start_date", None))
        e = a.get("end_date", getattr(self.instance, "end_date", None))
        if e and s and e < s:
            raise serializers.ValidationError({"end_date": "Must be on or after the start date."})
        return a


class ProjectSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    enrollment_no = serializers.CharField(source="student.enrollment_no", read_only=True)

    class Meta:
        model = StudentProject
        fields = ["id", "title", "description", "tech_stack", "repo_url", "started_on", "completed_on", "student_name", "enrollment_no"]
        read_only_fields = ["student_name", "enrollment_no"]

    def validate(self, a):
        s = a.get("started_on", getattr(self.instance, "started_on", None))
        e = a.get("completed_on", getattr(self.instance, "completed_on", None))
        if s and e and e < s:
            raise serializers.ValidationError({"completed_on": "Must be on or after the start date."})
        return a


class VerifySerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["VERIFY", "REJECT"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
