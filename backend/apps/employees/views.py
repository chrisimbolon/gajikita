# =============================================================================
# === backend/apps/employees/views.py ===
# =============================================================================
"""
The worker's login (G2a):

  POST /api/worker/login/  {phone, pin}           -> access + refresh tokens
  POST /api/worker/pin/    {current_pin, new_pin} -> change PIN (required after HR sets one)

HR's employee screens come in G2b.
"""
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.sessions import new_refresh

from .models import Employee
from .worker_login import LoginError, change_pin, check_login


class WorkerLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        try:
            emp = check_login(request.data.get("phone", ""), request.data.get("pin", ""))
        except LoginError as err:
            code = status.HTTP_423_LOCKED if err.locked_minutes else status.HTTP_400_BAD_REQUEST
            return Response({"success": False, "message": err.message, "locked_minutes": err.locked_minutes},
                            status=code)
        refresh = new_refresh(emp.user)                                                   # G33-4: 30 days
        return Response({
            "success": True,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "must_change_pin": emp.must_change_pin,
            "employee": {"id": str(emp.id), "employee_no": emp.employee_no, "full_name": emp.full_name,
                         "organization": emp.organization.name},
        })


class WorkerPinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        emp = Employee.objects.filter(user=request.user, status=Employee.Status.ACTIVE).select_related("user").first()
        if emp is None:
            return Response({"success": False, "message": "Akun ini belum terhubung ke data karyawan aktif."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            change_pin(emp, request.data.get("current_pin", ""), request.data.get("new_pin", ""))
        except ValueError as err:
            return Response({"success": False, "message": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, "message": "PIN berhasil diganti."})
