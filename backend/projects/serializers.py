from rest_framework import serializers

from scans.serializers import ScanSerializer

from .models import Project, ProjectPage, ProjectVersion
from .urlnorm import InvalidUrl, normalize_url

URL_MAX = 700  # projects.base_url / project_pages.url are VARCHAR(700)


def clean_url(value: str) -> str:
    """Same rules as the frontend (see urlnorm); the stored value is the normalized one."""
    try:
        url = normalize_url(value)
    except InvalidUrl as e:
        raise serializers.ValidationError(str(e)) from None
    if len(url) > URL_MAX:
        raise serializers.ValidationError('주소가 너무 길어요.')
    return url


class PageSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = ProjectPage
        fields = ['page_id', 'project_id', 'url', 'title', 'created_at']
        read_only_fields = ['page_id', 'created_at']

    def validate_url(self, value):
        return clean_url(value)


class VersionSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(read_only=True)
    created_by = serializers.IntegerField(source='created_by_id', read_only=True)

    class Meta:
        model = ProjectVersion
        fields = ['version_id', 'project_id', 'version_no', 'created_by', 'created_at']
        read_only_fields = fields


class ProjectSerializer(serializers.ModelSerializer):
    team_id = serializers.IntegerField(read_only=True)
    created_by = serializers.IntegerField(source='created_by_id', read_only=True)

    class Meta:
        model = Project
        fields = ['project_id', 'team_id', 'name', 'base_url', 'created_by', 'created_at', 'updated_at']
        read_only_fields = ['project_id', 'created_at', 'updated_at']

    def validate_base_url(self, value):
        return clean_url(value)


class ProjectDetailSerializer(ProjectSerializer):
    """P2: the project with its pages, versions (newest first) and the scans of the latest version."""

    pages = serializers.SerializerMethodField()
    versions = serializers.SerializerMethodField()
    latest_scans = serializers.SerializerMethodField()

    class Meta(ProjectSerializer.Meta):
        fields = [*ProjectSerializer.Meta.fields, 'pages', 'versions', 'latest_scans']
        read_only_fields = fields

    def get_pages(self, project):
        return PageSerializer(project.pages.order_by('page_id'), many=True).data

    def get_versions(self, project):
        return VersionSerializer(project.versions.order_by('-version_no'), many=True).data

    def get_latest_scans(self, project):
        latest = project.versions.order_by('-version_no').first()
        return ScanSerializer(latest.scans.order_by('scan_id'), many=True).data if latest else []
