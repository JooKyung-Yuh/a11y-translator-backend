from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from scans.permissions import get_scan_for

from .serializers import TaskSerializer
from .services import TaskError, generate_tasks


class ScanTasks(APIView):
    """K2  POST /api/scans/<scan_id>/tasks/  -- tasks from the scan's issues, auto-assigned (no duplicates per fingerprint).
    Filed scans get this automatically when they finish; call it after filing an unfiled scan (P5)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)
        try:
            created, existing = generate_tasks(scan)
        except TaskError as e:
            raise ValidationError(str(e)) from None
        data = {'created': TaskSerializer(created, many=True).data, 'existing': TaskSerializer(existing, many=True).data}
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
