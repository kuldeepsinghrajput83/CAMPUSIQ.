from django.utils import timezone
from rest_framework import serializers

from .models import ApplicationStatus, Company, DriveStatus, PlacementApplication, PlacementDrive


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "website", "industry", "description"]

    def validate_name(self, v):
        v = v.strip()
        qs = Company.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Company already exists.")
        return v


class DriveSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    allowed_branch_names = serializers.SerializerMethodField()
    applicants_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = PlacementDrive
        fields = ["id", "company", "company_name", "title", "description", "package_lpa", "min_cgpa", "max_backlogs",
                  "allowed_branches", "allowed_branch_names", "department", "academic_year", "deadline", "status",
                  "created_at", "applicants_count"]
        read_only_fields = ["created_at"]

    def get_allowed_branch_names(self, obj):
        return [b.name for b in obj.allowed_branches.all()]

    def validate(self, a):
        status = a.get("status", getattr(self.instance, "status", DriveStatus.DRAFT))
        deadline = a.get("deadline", getattr(self.instance, "deadline", None))
        if status == DriveStatus.OPEN and deadline and deadline <= timezone.now() and (not self.instance or "deadline" in a or "status" in a):
            raise serializers.ValidationError({"deadline": "An open drive needs a future deadline."})
        dept = a.get("department", getattr(self.instance, "department", None))
        branches = a.get("allowed_branches")
        if dept and branches and any(b.department_id != dept.id for b in branches):
            raise serializers.ValidationError({"allowed_branches": "All branches must belong to the selected department."})
        return a


class ApplicationSerializer(serializers.ModelSerializer):
    drive_title = serializers.CharField(source="drive.title", read_only=True)
    company_name = serializers.CharField(source="drive.company.name", read_only=True)
    package_lpa = serializers.DecimalField(source="drive.package_lpa", max_digits=6, decimal_places=2, read_only=True)

    class Meta:
        model = PlacementApplication
        fields = ["id", "drive", "drive_title", "company_name", "package_lpa", "status", "remarks", "applied_at", "updated_at"]
        read_only_fields = fields


class BulkStatusSerializer(serializers.Serializer):
    applications = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=500)
    status = serializers.ChoiceField(choices=ApplicationStatus.choices)
    remarks = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    drive = serializers.PrimaryKeyRelatedField(queryset=PlacementDrive.objects.all(), required=False)
