import secrets

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from audit.services import log_action

from .models import PHONE_VALIDATOR, Faculty, Role, Student, User


def generate_temp_password():
    return secrets.token_urlsafe(9)


def check_student_structure(department, branch, course, batch, admission_year, current_semester):
    """Cross-field integrity for Student rows. Returns {field: message}."""
    errors = {}
    if branch.department_id != department.id:
        errors["branch"] = "Branch does not belong to the selected department."
    if course.department_id != department.id:
        errors["course"] = "Course does not belong to the selected department."
    if batch.course_id != course.id or batch.branch_id != branch.id:
        errors["batch"] = "Batch does not match the selected course and branch."
    elif batch.admission_year != admission_year:
        errors["admission_year"] = "Admission year does not match the batch."
    if current_semester > course.duration_semesters:
        errors["current_semester"] = f"Course has only {course.duration_semesters} semesters."
    return errors


class UserBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "phone", "role", "must_change_password"]
        read_only_fields = fields


class StudentSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    full_name = serializers.CharField(read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    batch_name = serializers.CharField(source="batch.name", read_only=True)

    class Meta:
        model = Student
        fields = [
            "id", "username", "enrollment_no", "first_name", "last_name", "full_name", "email", "phone",
            "department", "department_name", "branch", "branch_name", "course", "course_name", "batch",
            "batch_name", "admission_year", "academic_year", "current_semester", "status",
        ]
        read_only_fields = fields


class StudentWriteSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=16, required=False, allow_blank=True, validators=[PHONE_VALIDATOR])
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = Student
        fields = [
            "id", "enrollment_no", "first_name", "last_name", "email", "phone", "password", "department", "branch",
            "course", "batch", "admission_year", "academic_year", "current_semester", "status",
        ]

    def validate_enrollment_no(self, value):
        value = value.strip()
        if not value.replace("-", "").replace("/", "").isalnum() or not 4 <= len(value) <= 30:
            raise serializers.ValidationError("4-30 characters: letters, digits, '-' or '/'.")
        if not self.instance and User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this login already exists.")
        return value

    def validate_email(self, value):
        value = value.lower()
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user_id)
        if qs.exists():
            raise serializers.ValidationError("This email is already in use.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        g = lambda k: attrs.get(k, getattr(self.instance, k, None))  # noqa: E731
        errors = check_student_structure(
            g("department"), g("branch"), g("course"), g("batch"), g("admission_year"), g("current_semester")
        )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    @transaction.atomic
    def create(self, validated):
        user_data = {k: validated.pop(k) for k in ("first_name", "last_name", "email", "phone") if k in validated}
        password = validated.pop("password", None)
        user = User.objects.create_user(
            username=validated["enrollment_no"], password=password or generate_temp_password(), role=Role.STUDENT,
            must_change_password=not password, **user_data,
        )
        return Student.objects.create(user=user, **validated)

    @transaction.atomic
    def update(self, instance, validated):
        user = instance.user
        for k in ("first_name", "last_name", "email", "phone"):
            if k in validated:
                setattr(user, k, validated.pop(k))
        password = validated.pop("password", None)
        if password:
            user.set_password(password)
        if "enrollment_no" in validated:
            user.username = validated["enrollment_no"]
        if "status" in validated:
            user.is_active = validated["status"] == "ACTIVE"
        user.save()
        for k, v in validated.items():
            setattr(instance, k, v)
        instance.save()
        return instance


class FacultySerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    full_name = serializers.CharField(read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)

    class Meta:
        model = Faculty
        fields = [
            "id", "username", "employee_id", "first_name", "last_name", "full_name", "email", "phone",
            "department", "department_name", "designation", "is_active",
        ]
        read_only_fields = fields


class FacultyWriteSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=16, required=False, allow_blank=True, validators=[PHONE_VALIDATOR])
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    is_active = serializers.BooleanField(required=False, default=True)

    class Meta:
        model = Faculty
        fields = [
            "id", "employee_id", "first_name", "last_name", "email", "phone", "password", "department",
            "designation", "is_active",
        ]

    def validate_employee_id(self, value):
        value = value.strip()
        if not self.instance and User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this login already exists.")
        return value

    def validate_email(self, value):
        value = value.lower()
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user_id)
        if qs.exists():
            raise serializers.ValidationError("This email is already in use.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    @transaction.atomic
    def create(self, validated):
        user_data = {k: validated.pop(k) for k in ("first_name", "last_name", "email", "phone") if k in validated}
        active = validated.pop("is_active", True)
        password = validated.pop("password", None)
        user = User.objects.create_user(
            username=validated["employee_id"], password=password or generate_temp_password(), role=Role.FACULTY,
            is_active=active, must_change_password=not password, **user_data,
        )
        return Faculty.objects.create(user=user, **validated)

    @transaction.atomic
    def update(self, instance, validated):
        user = instance.user
        for k in ("first_name", "last_name", "email", "phone"):
            if k in validated:
                setattr(user, k, validated.pop(k))
        if "is_active" in validated:
            user.is_active = validated.pop("is_active")
        password = validated.pop("password", None)
        if password:
            user.set_password(password)
        if "employee_id" in validated:
            user.username = validated["employee_id"]
        user.save()
        for k, v in validated.items():
            setattr(instance, k, v)
        instance.save()
        return instance


class LoginSerializer(TokenObtainPairSerializer):
    role = serializers.ChoiceField(choices=Role.choices, required=False, write_only=True)

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        return token

    def validate(self, attrs):
        role = attrs.get("role")
        request = self.context.get("request")
        raw_user = str(attrs.get(self.username_field, "")).strip()
        if raw_user:
            attrs[self.username_field] = raw_user
            if not User.objects.filter(username=raw_user).exists():
                matched = User.objects.filter(username__iexact=raw_user).values_list("username", flat=True).first()
                if matched:
                    attrs[self.username_field] = matched
        try:
            data = super().validate(attrs)
            if role and self.user.role != role:
                raise AuthenticationFailed(self.error_messages["no_active_account"], "no_active_account")
        except AuthenticationFailed:
            log_action(None, "LOGIN_FAILED", "User", "", {"username": str(attrs.get(self.username_field, ""))[:150]}, request)
            raise
        data["user"] = UserBriefSerializer(self.user).data
        log_action(self.user, "LOGIN", "User", self.user.pk, request=request)
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ProfileUpdateSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(max_length=16, required=False, allow_blank=True, validators=[PHONE_VALIDATOR])
    email = serializers.EmailField(required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone"]

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError("This email is already in use.")
        return value


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        if attrs["new_password"] == attrs["old_password"]:
            raise serializers.ValidationError({"new_password": "New password must differ from the current one."})
        validate_password(attrs["new_password"], self.context["request"].user)
        return attrs
