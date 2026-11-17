from rest_framework import serializers

from .models import Scan


class ScanSerializer(serializers.ModelSerializer):
    """Scan columns as in docs/db/schema.sql (ids as integers, user links as ids)."""

    version_id = serializers.IntegerField(read_only=True)
    page_id = serializers.IntegerField(read_only=True)
    scanned_by = serializers.IntegerField(source='scanned_by_id', read_only=True)

    class Meta:
        model = Scan
        fields = ['scan_id', 'version_id', 'page_id', 'target_url', 'status', 'scanned_by', 'wcag_standard',
                  'viewport_width', 'page_height', 'error_message', 'scanned_at', 'filed_at']
        read_only_fields = fields
