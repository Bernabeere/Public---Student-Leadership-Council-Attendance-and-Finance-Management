import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("slc_members", "0004_feesettings_review_remarks"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [

        migrations.CreateModel(
            name="AttendanceSession",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "title",
                    models.CharField(
                        max_length=200,
                        verbose_name="Activity or Meeting Name",
                    ),
                ),
                ("school_year", models.CharField(max_length=20)),
                ("date", models.DateField()),
                ("scheduled_start_time", models.TimeField()),
                ("time_in_deadline", models.TimeField()),
                ("expected_time_out", models.TimeField()),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("SCHEDULED", "Scheduled"),
                            ("ONGOING", "Ongoing"),
                            ("COMPLETED", "Completed"),
                            ("CANCELLED", "Cancelled"),
                        ],
                        default="SCHEDULED",
                        max_length=20,
                    ),
                ),
                ("remarks", models.TextField(blank=True)),
                ("date_created", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="attendance_sessions_created",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "fee_settings",
                    models.ForeignKey(
                        limit_choices_to={"status": "APPROVED"},
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="attendance_sessions",
                        to="slc_members.feesettings",
                    ),
                ),
            ],
            options={
                "verbose_name": "Attendance Session",
                "verbose_name_plural": "Attendance Sessions",
                "ordering": ["-date", "-scheduled_start_time"],
            },
        ),

        migrations.CreateModel(
            name="AttendanceRecord",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("time_in", models.DateTimeField(blank=True, null=True)),
                (
                    "time_in_method",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("MANUAL", "Manual Encoding"),
                            ("QR", "QR Code Scanning"),
                        ],
                        max_length=10,
                    ),
                ),
                ("time_out", models.DateTimeField(blank=True, null=True)),
                (
                    "time_out_method",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("MANUAL", "Manual Encoding"),
                            ("QR", "QR Code Scanning"),
                        ],
                        max_length=10,
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PRESENT", "Present"),
                            ("LATE", "Late"),
                            ("ABSENT", "Absent"),
                            ("INCOMPLETE", "Incomplete"),
                        ],
                        default="INCOMPLETE",
                        max_length=20,
                    ),
                ),
                (
                    "missing_time_in_fine",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=10,
                    ),
                ),
                (
                    "missing_time_out_fine",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=10,
                    ),
                ),
                (
                    "late_time_in_fine",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=10,
                    ),
                ),
                (
                    "early_time_out_fine",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=10,
                    ),
                ),
                (
                    "total_fine",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=10,
                    ),
                ),
                ("fine_assessed", models.BooleanField(default=False)),
                ("remarks", models.TextField(blank=True)),
                ("date_created", models.DateTimeField(auto_now_add=True)),
                ("date_updated", models.DateTimeField(auto_now=True)),
                (
                    "member",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="attendance_records",
                        to="slc_members.member",
                    ),
                ),
                (
                    "session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attendance_records",
                        to="slc_members.attendancesession",
                    ),
                ),
            ],
            options={
                "verbose_name": "Attendance Record",
                "verbose_name_plural": "Attendance Records",
                "ordering": ["member__last_name", "member__first_name"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("session", "member"),
                        name="unique_attendance_per_session",
                    ),
                ],
            },
        ),
    ]