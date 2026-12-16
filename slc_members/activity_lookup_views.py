
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.db.models.functions import Lower

from .models import SchoolActivity
from .attendance_views import can_submit_session_request


@login_required
def approved_school_activities_by_year(request):
    if not can_submit_session_request(request.user):
        return JsonResponse(
            {
                "success": False,
                "message": "Access denied."
            },
            status=403
        )

    school_year = request.GET.get("school_year", "").strip()

    if not school_year:
        return JsonResponse({
            "success": True,
            "activities": []
        })

    activities = SchoolActivity.objects.filter(
        approval_status="APPROVED",
        school_year=school_year
    ).order_by(
        Lower("title"),
        "id"
    )

    return JsonResponse({
        "success": True,
        "activities": [
            {
                "id": activity.id,
                "title": activity.title
            }
            for activity in activities
        ]
    })
