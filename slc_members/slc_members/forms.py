
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    Member,
    AnnualMembership,
    AnnualMembershipPayment,
    AttendanceFinePayment,
    FeeSettings,
    SchoolActivity,
    AttendanceSession,
    AttendanceSessionRequest,
    AttendanceRecord,
    ContributionEvent,
    ContributionEventRequest,
    EventContributionPayment,
)

from .fee_utils import get_active_fee_settings


# =====================================================
# COMMON FORM STYLING
# =====================================================

def apply_form_control_styles(form):
    """Applies consistent Bootstrap-compatible styling."""
    for field in form.fields.values():
        widget = field.widget

        if isinstance(widget, (
            forms.HiddenInput,
            forms.CheckboxInput,
            forms.RadioSelect,
        )):
            continue

        css_class = (
            "form-select"
            if isinstance(widget, forms.Select)
            else "form-control"
        )

        existing_class = widget.attrs.get("class", "")
        widget.attrs["class"] = f"{existing_class} {css_class}".strip()


# =====================================================
# SCHOOL ACTIVITY PROPOSAL FORM
# =====================================================

class SchoolActivityForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select School Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="School Year",
    )

    class Meta:
        model = SchoolActivity
        fields = [
            "title",
            "school_year",
            "description",
            "start_date",
            "end_date",
            "venue",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "e.g. SLC Intramurals 2026",
            }),
            "description": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "Describe the proposed School Activity",
            }),
            "start_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "end_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "venue": forms.TextInput(attrs={
                "placeholder": "Enter activity venue (Optional)",
            }),
        }

        labels = {
            "title": "School Activity Name",
            "school_year": "School Year",
            "description": "Activity Description",
            "start_date": "Activity Start Date",
            "end_date": "Activity End Date",
            "venue": "Venue",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and end_date and end_date < start_date:
            self.add_error(
                "end_date",
                "The activity end date cannot be earlier than its start date."
            )

        return cleaned_data


# =====================================================
# MEMBER FORM
# =====================================================

class MemberForm(forms.ModelForm):

    class Meta:
        model = Member

        fields = [
            "student_id_number",
            "first_name",
            "middle_name",
            "last_name",
            "gender",
            "suffix",
            "contact_number",
            "email",
        ]

        widgets = {
            "student_id_number": forms.TextInput(attrs={
                "placeholder": "Enter Student ID Number",
            }),
            "first_name": forms.TextInput(attrs={
                "placeholder": "Enter First Name",
            }),
            "middle_name": forms.TextInput(attrs={
                "placeholder": "Enter Middle Name (Optional)",
            }),
            "last_name": forms.TextInput(attrs={
                "placeholder": "Enter Last Name",
            }),
            "gender": forms.Select(),
            "suffix": forms.TextInput(attrs={
                "placeholder": "e.g. Jr., III (Optional)",
            }),
            "contact_number": forms.TextInput(attrs={
                "placeholder": "Enter Contact Number",
            }),
            "email": forms.EmailInput(attrs={
                "placeholder": "Enter Email Address",
            }),
        }

        labels = {
            "student_id_number": "Student ID Number",
            "first_name": "First Name",
            "middle_name": "Middle Name",
            "last_name": "Last Name",
            "gender": "Gender",
            "suffix": "Suffix",
            "contact_number": "Contact Number",
            "email": "Email Address",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        self.fields["student_id_number"].widget.attrs.update({
            "autocomplete": "off",
        })

        self.fields["gender"].empty_label = "Select Gender"


# =====================================================
# ANNUAL MEMBERSHIP FORM
# =====================================================

class AnnualMembershipForm(forms.ModelForm):

    member_search = forms.CharField(
        required=False,
        label="Search Student",
        widget=forms.TextInput(attrs={
            "placeholder": "Type Student Name or ID Number",
            "autocomplete": "off",
            "id": "student-search",
        })
    )

    SCHOOL_YEAR_CHOICES = [
        ("", "Select School Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="School Year",
    )

    PROGRAM_CHOICES = [
        ("Bachelor of Science in Information Systems (BSIS)", "Bachelor of Science in Information Systems (BSIS)"),
        ("Bachelor of Science in Accountancy (BSA)", "Bachelor of Science in Accountancy (BSA)"),
        ("Bachelor of Science in Accounting Information Systems (BSAIS)", "Bachelor of Science in Accounting Information Systems (BSAIS)"),
        ("Bachelor of Science in Tourism Management (BSTM)", "Bachelor of Science in Tourism Management (BSTM)"),
        ("Bachelor of Science in Entrepreneurship with Specialization in Microfinance (BSE)", "Bachelor of Science in Entrepreneurship with Specialization in Microfinance (BSE)"),
        ("Bachelor of Science in Criminology (BSCRIM)", "Bachelor of Science in Criminology (BSCRIM)"),
    ]

    YEAR_LEVEL_CHOICES = [
        ("First Year", "First Year"),
        ("First Year Irregular", "First Year Irregular"),
        ("Second Year", "Second Year"),
        ("Second Year Irregular", "Second Year Irregular"),
        ("Third Year", "Third Year"),
        ("Third Year Irregular", "Third Year Irregular"),
        ("Fourth Year", "Fourth Year"),
        ("Fourth Year Irregular", "Fourth Year Irregular"),
    ]

    BLOCK_CHOICES = [
        (f"Block {i}", f"Bloc {i}")
        for i in range(1, 31)
    ] + [
        ("Others", "Others - Please specify")
    ]

    block_section = forms.ChoiceField(
        choices=[("", "Select Bloc")] + BLOCK_CHOICES,
        required=False,
        label="Bloc / Section",
    )

    block_section_other = forms.CharField(
        required=False,
        label="Please specify",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter Bloc / Section",
        })
    )

    POSITION_CHOICES = [
        ("President", "President"),
        ("Vice President", "Vice President"),
        ("Secretary", "Secretary"),
        ("Assistant Secretary", "Assistant Secretary"),
        ("Treasurer", "Treasurer"),
        ("Assistant Treasurer", "Assistant Treasurer"),
        ("Auditor", "Auditor"),
        ("Public Information Officer (PIO)", "Public Information Officer (PIO)"),
        ("Peace Officer", "Peace Officer"),
        ("Grade / Year Level Representative", "Grade / Year Level Representative"),
        ("Member", "Member"),
        ("Others", "Others - Please specify"),
    ]

    position = forms.ChoiceField(
        choices=[("", "Select SLC Position")] + POSITION_CHOICES,
        required=True,
        label="SLC Position",
    )

    position_other = forms.CharField(
        required=False,
        label="Please specify position",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter SLC Position",
        })
    )

    program = forms.ChoiceField(
        choices=[("", "Select Course / Program")] + PROGRAM_CHOICES,
        required=True,
        label="Course / Program",
    )

    year_level = forms.ChoiceField(
        choices=[("", "Select Year Level")] + YEAR_LEVEL_CHOICES,
        required=True,
        label="Year Level",
    )

    class Meta:
        model = AnnualMembership

        fields = [
            "member",
            "school_year",
            "program",
            "year_level",
            "block_section",
            "block_section_other",
            "position",
            "position_other",
            "enrollment_status",
            "date_joined",
            "date_stopped",
        ]

        widgets = {
            "member": forms.HiddenInput(),
            "date_joined": forms.DateInput(attrs={"type": "date"}),
            "date_stopped": forms.DateInput(attrs={"type": "date"}),
        }

        labels = {
            "enrollment_status": "Enrollment Status",
            "date_joined": "Date Joined",
            "date_stopped": "Date Stopped",
        }

        help_texts = {
            "date_stopped": (
                "First day the student was no longer in school. Fines, "
                "activities and contributions from this date onward are "
                "not charged to the student."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        if self.instance and self.instance.pk:
            block_value = self.instance.block_section
            standard_blocks = [
                f"Block {i}" for i in range(1, 31)
            ]

            if block_value:
                if block_value in standard_blocks:
                    self.initial["block_section"] = block_value
                else:
                    self.initial["block_section"] = "Others"
                    self.initial["block_section_other"] = block_value

            position_value = self.instance.position
            standard_positions = [
                value for value, label in self.POSITION_CHOICES
            ]

            if position_value:
                if position_value in standard_positions:
                    self.initial["position"] = position_value
                else:
                    self.initial["position"] = "Others"
                    self.initial["position_other"] = position_value

    def clean(self):
        cleaned_data = super().clean()

        block = cleaned_data.get("block_section")
        block_other = cleaned_data.get("block_section_other")
        position = cleaned_data.get("position")
        position_other = cleaned_data.get("position_other")

        if block == "Others" and not block_other:
            self.add_error(
                "block_section_other",
                "Please specify the Bloc / Section."
            )

        if position == "Others" and not position_other:
            self.add_error(
                "position_other",
                "Please specify the SLC Position."
            )

        status = cleaned_data.get("enrollment_status")
        date_stopped = cleaned_data.get("date_stopped")
        date_joined = cleaned_data.get("date_joined")

        if status == "STOPPED":
            if not date_stopped:
                self.add_error(
                    "date_stopped",
                    "Please enter the Date Stopped for a STOPPED student."
                )
            elif date_joined and date_stopped < date_joined:
                self.add_error(
                    "date_stopped",
                    "The Date Stopped cannot be earlier than the Date Joined."
                )
        else:
            cleaned_data["date_stopped"] = None

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)

        if self.cleaned_data.get("block_section") == "Others":
            instance.block_section = self.cleaned_data.get(
                "block_section_other"
            )

        if self.cleaned_data.get("position") == "Others":
            instance.position = self.cleaned_data.get(
                "position_other"
            )

        if commit:
            instance.save()

        return instance


# =====================================================
# ANNUAL MEMBERSHIP PAYMENT FORM
# =====================================================

class AnnualMembershipPaymentForm(forms.ModelForm):

    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Payment Amount",
        widget=forms.NumberInput(attrs={
            "min": "0.01",
            "step": "0.01",
            "placeholder": "Enter Payment Amount",
        })
    )

    class Meta:
        model = AnnualMembershipPayment
        fields = ["amount", "payment_method", "remarks"]

        widgets = {
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter additional payment remarks",
            }),
        }

        labels = {
            "payment_method": "Payment Method",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        self.membership = kwargs.pop("membership", None)
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        if self.membership:
            balance = self.membership.membership_fee_balance
            if balance is not None and balance > Decimal("0.00"):
                self.fields["amount"].initial = balance
                self.fields["amount"].widget.attrs["max"] = str(balance)

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if self.membership:
            if not self.membership.membership_fee_required:
                raise ValidationError(
                    "This membership does not have a membership fee obligation."
                )

            balance = self.membership.membership_fee_balance

            if balance is None:
                raise ValidationError(
                    "The membership fee requires review before payment can be recorded."
                )

            if balance <= Decimal("0.00"):
                raise ValidationError(
                    "This membership fee has already been fully paid."
                )

            if amount is not None and amount > balance:
                self.add_error(
                    "amount",
                    f"Payment cannot exceed the remaining membership balance of ₱{balance:,.2f}."
                )

        return cleaned_data


# =====================================================
# ATTENDANCE FINE PAYMENT FORM
# =====================================================

class AttendanceFinePaymentForm(forms.ModelForm):

    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Payment Amount",
        widget=forms.NumberInput(attrs={
            "min": "0.01",
            "step": "0.01",
            "placeholder": "Enter Payment Amount",
        })
    )

    class Meta:
        model = AttendanceFinePayment
        fields = ["amount", "payment_method", "remarks"]

        widgets = {
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter additional payment remarks",
            }),
        }

        labels = {
            "payment_method": "Payment Method",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        self.fine_charge = kwargs.pop("fine_charge", None)
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        if self.fine_charge:
            balance = self.fine_charge.balance
            if balance is not None and balance > Decimal("0.00"):
                self.fields["amount"].initial = balance
                self.fields["amount"].widget.attrs["max"] = str(balance)

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if self.fine_charge:
            if self.fine_charge.is_out_of_coverage:
                raise ValidationError(
                    "This fine is dated on or after the student's Date "
                    "Stopped, so it is no longer payable. Anything already "
                    "paid for it is tagged FOR REFUND."
                )

            balance = self.fine_charge.balance

            if balance <= Decimal("0.00"):
                raise ValidationError(
                    "This attendance fine has already been fully paid."
                )

            if amount is not None and amount > balance:
                self.add_error(
                    "amount",
                    f"Payment cannot exceed the remaining fine balance of ₱{balance:,.2f}."
                )

        return cleaned_data


# =====================================================
# PAYMENT EDIT FORMS
# =====================================================

class PaymentEditReasonMixin:
    """Adds a required explanation for every payment edit."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Add this custom field directly to the form instance.
        # It is not a database model field, so it must NOT be placed
        # inside the ModelForm Meta.fields list.
        self.fields["edit_reason"] = forms.CharField(
            required=True,
            label="Reason for Editing",
            widget=forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Explain why this payment record needs to be edited.",
            }),
            help_text=(
                "This explanation will be saved in the payment audit history."
            ),
        )

        apply_form_control_styles(self)

        if self.instance and self.instance.pk:
            if self.instance.status == "VOIDED":
                raise ValidationError(
                    "A voided payment cannot be edited."
                )


class AnnualMembershipPaymentEditForm(
    PaymentEditReasonMixin,
    forms.ModelForm
):

    class Meta:
        model = AnnualMembershipPayment
        fields = [
            "payment_date",
            "amount",
            "payment_method",
            "reference_number",
            "remarks",
        ]

        widgets = {
            "payment_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
            }),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
            }),
        }

        labels = {
            "payment_date": "Payment Date",
            "amount": "Payment Amount",
            "payment_method": "Payment Method",
            "reference_number": "Reference Number",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        self.membership = kwargs.pop("membership", None)
        super().__init__(*args, **kwargs)

        if self.membership is None and self.instance.pk:
            self.membership = self.instance.annual_membership

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if self.membership and amount is not None:
            if not self.membership.membership_fee_required:
                raise ValidationError(
                    "This membership does not have a membership fee obligation."
                )

            balance = self.membership.membership_fee_balance

            if balance is None:
                raise ValidationError(
                    "The membership fee requires review before this payment can be edited."
                )

            # Add the current payment back to the balance because it is
            # already included in the membership's recorded payments.
            current_amount = (
                self.instance.amount
                if self.instance.pk and self.instance.status == "ACTIVE"
                else Decimal("0.00")
            )

            maximum_amount = balance + current_amount

            if amount > maximum_amount:
                self.add_error(
                    "amount",
                    (
                        "The revised payment cannot exceed the remaining "
                        f"membership balance plus this payment (₱{maximum_amount:,.2f})."
                    )
                )

        return cleaned_data


class AttendanceFinePaymentEditForm(
    PaymentEditReasonMixin,
    forms.ModelForm
):

    class Meta:
        model = AttendanceFinePayment
        fields = [
            "payment_date",
            "amount",
            "payment_method",
            "reference_number",
            "remarks",
        ]

        widgets = {
            "payment_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
            }),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
            }),
        }

        labels = {
            "payment_date": "Payment Date",
            "amount": "Payment Amount",
            "payment_method": "Payment Method",
            "reference_number": "Reference Number",
            "remarks": "Remarks",
        }

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if amount is not None and self.instance.pk:
            if self.instance.status == "VOIDED":
                raise ValidationError(
                    "A voided payment cannot be edited."
                )

            # The view must also verify that the revised amount does not
            # fall below the payment's existing fine allocations.
            if amount <= Decimal("0.00"):
                self.add_error(
                    "amount",
                    "Payment amount must be greater than zero."
                )

        return cleaned_data


class EventContributionPaymentEditForm(
    PaymentEditReasonMixin,
    forms.ModelForm
):

    class Meta:
        model = EventContributionPayment
        fields = [
            "payment_date",
            "amount",
            "payment_method",
            "reference_number",
            "remarks",
        ]

        widgets = {
            "payment_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
            }),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
            }),
        }

        labels = {
            "payment_date": "Payment Date",
            "amount": "Payment Amount",
            "payment_method": "Payment Method",
            "reference_number": "Reference Number",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        self.student_contribution = kwargs.pop(
            "student_contribution",
            None
        )
        super().__init__(*args, **kwargs)

        if self.student_contribution is None and self.instance.pk:
            self.student_contribution = self.instance.student_contribution

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if self.student_contribution and amount is not None:
            if self.student_contribution.is_out_of_coverage:
                raise ValidationError(
                    "This contribution is outside the student's coverage."
                )

            legacy_event = (
                self.student_contribution.contribution_event
            )

            if legacy_event is not None and legacy_event.status != "OPEN":
                raise ValidationError(
                    "This event is closed for collection."
                )

            balance = self.student_contribution.balance

            current_amount = (
                self.instance.amount
                if self.instance.pk and self.instance.status == "ACTIVE"
                else Decimal("0.00")
            )

            maximum_amount = balance + current_amount

            if amount > maximum_amount:
                self.add_error(
                    "amount",
                    (
                        "The revised payment cannot exceed the remaining "
                        f"contribution balance plus this payment (₱{maximum_amount:,.2f})."
                    )
                )

        return cleaned_data


# =====================================================
# PAYMENT VOID FORM
# =====================================================

class PaymentVoidForm(forms.Form):

    void_reason = forms.CharField(
        required=True,
        label="Reason for Voiding",
        widget=forms.Textarea(attrs={
            "rows": 4,
            "placeholder": (
                "Explain why this payment must be voided. "
                "For example: duplicate entry, incorrect amount, "
                "or payment recorded in error."
            ),
        }),
        help_text=(
            "Voiding does not delete the payment or its receipt number. "
            "The reason and the person who voided it will be recorded."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

    def clean_void_reason(self):
        reason = self.cleaned_data.get("void_reason", "").strip()

        if not reason:
            raise ValidationError(
                "A reason is required before a payment can be voided."
            )

        if len(reason) < 5:
            raise ValidationError(
                "Please provide a more detailed reason for voiding this payment."
            )

        return reason


# =====================================================
# EVENT CONTRIBUTION FORM
# =====================================================

class ContributionEventForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select Academic Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="Academic Year",
    )

    class Meta:
        model = ContributionEvent
        fields = [
            "title",
            "school_year",
            "contribution_amount",
            "description",
            "status",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "e.g. Teacher's Day Celebration",
            }),
            "contribution_amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
                "placeholder": "Enter Contribution Amount",
            }),
            "description": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter contribution details or purpose",
            }),
        }

        labels = {
            "title": "Contribution / Event Name",
            "contribution_amount": "Contribution Amount per Student",
            "description": "Description / Purpose",
            "status": "Collection Status",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

    def clean_contribution_amount(self):
        amount = self.cleaned_data.get("contribution_amount")
        if amount is None or amount <= Decimal("0.00"):
            raise ValidationError(
                "Contribution amount must be greater than zero."
            )
        return amount


# =====================================================
# CONTRIBUTION EVENT REQUEST FORM
# =====================================================

class ContributionEventRequestForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select Academic Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="Academic Year",
    )

    class Meta:
        model = ContributionEventRequest
        fields = [
            "title",
            "school_year",
            "contribution_amount",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "Enter Name of the Activity",
            }),
            "contribution_amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
                "placeholder": "Enter Amount to be Collected",
            }),
        }

        labels = {
            "title": "Name of the Activity",
            "contribution_amount": "Amount to be Collected",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

    def clean_contribution_amount(self):
        amount = self.cleaned_data.get("contribution_amount")
        if amount is None or amount <= Decimal("0.00"):
            raise ValidationError(
                "Amount to be collected must be greater than zero."
            )
        return amount


# =====================================================
# EVENT CONTRIBUTION PAYMENT FORM
# =====================================================

class EventContributionPaymentForm(forms.ModelForm):

    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Payment Amount",
        widget=forms.NumberInput(attrs={
            "min": "0.01",
            "step": "0.01",
            "placeholder": "Enter Payment Amount",
        })
    )

    class Meta:
        model = EventContributionPayment
        fields = ["amount", "payment_method", "remarks"]

        widgets = {
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter additional payment remarks",
            }),
        }

        labels = {
            "amount": "Payment Amount",
            "payment_method": "Payment Method",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        self.student_contribution = kwargs.pop(
            "student_contribution",
            None
        )
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        if self.student_contribution:
            balance = self.student_contribution.balance
            if balance is not None and balance > Decimal("0.00"):
                self.fields["amount"].initial = balance
                self.fields["amount"].widget.attrs["max"] = str(balance)

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")

        if self.student_contribution:
            if self.student_contribution.is_out_of_coverage:
                raise ValidationError(
                    "This contribution was approved on or after the "
                    "student's Date Stopped, so it is no longer payable. "
                    "Anything already paid for it is tagged FOR REFUND."
                )

            balance = self.student_contribution.balance

            if balance <= Decimal("0.00"):
                raise ValidationError(
                    "This event contribution has already been fully paid."
                )

            legacy_event = self.student_contribution.contribution_event

            if legacy_event is not None and legacy_event.status != "OPEN":
                raise ValidationError(
                    "This event is closed for collection."
                )

            if amount is not None and amount > balance:
                self.add_error(
                    "amount",
                    f"Payment cannot exceed the remaining contribution balance of ₱{balance:,.2f}."
                )

        return cleaned_data


# =====================================================
# FEE SETTINGS PROPOSAL FORM
# =====================================================

class FeeSettingsForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select School Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="School Year",
    )

    class Meta:
        model = FeeSettings
        fields = [
            "school_year",
            "membership_fee",
            "missing_time_in_fine",
            "missing_time_out_fine",
            "late_time_in_fine",
            "early_time_out_fine",
            "effective_date",
            "remarks",
        ]

        widgets = {
            "membership_fee": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Enter Membership Fee"}),
            "missing_time_in_fine": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Enter Fine Amount"}),
            "missing_time_out_fine": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Enter Fine Amount"}),
            "late_time_in_fine": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Enter Fine Amount"}),
            "early_time_out_fine": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Enter Fine Amount"}),
            "effective_date": forms.DateInput(attrs={"type": "date"}),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter reason or additional remarks",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

    def clean(self):
        cleaned_data = super().clean()

        for field in [
            "membership_fee",
            "missing_time_in_fine",
            "missing_time_out_fine",
            "late_time_in_fine",
            "early_time_out_fine",
        ]:
            amount = cleaned_data.get(field)
            if amount is not None and amount < 0:
                self.add_error(field, "Amount cannot be negative.")

        return cleaned_data


# =====================================================
# ATTENDANCE SESSION FORM
# Legacy/direct session form retained for compatibility
# =====================================================

class AttendanceSessionForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select School Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="School Year",
    )

    class Meta:
        model = AttendanceSession
        fields = [
            "title",
            "school_year",
            "date",
            "scheduled_start_time",
            "time_in_deadline",
            "expected_time_out",
            "fee_settings",
            "remarks",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "e.g. SLC General Assembly",
            }),
            "date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_start_time": forms.TimeInput(attrs={"type": "time"}),
            "time_in_deadline": forms.TimeInput(attrs={"type": "time"}),
            "expected_time_out": forms.TimeInput(attrs={"type": "time"}),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter additional remarks",
            }),
        }

        labels = {
            "scheduled_start_time": "Scheduled Start Time",
            "time_in_deadline": "Time-in Deadline",
            "expected_time_out": "Expected Time-out",
            "fee_settings": "Approved Fee Settings",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_control_styles(self)

        self.fields["fee_settings"].queryset = FeeSettings.objects.filter(
            status="APPROVED"
        ).order_by(
            "-effective_date",
            "-date_reviewed",
            "-date_proposed"
        )
        self.fields["fee_settings"].empty_label = "Select Approved Fee Settings"

    def clean(self):
        cleaned_data = super().clean()

        start_time = cleaned_data.get("scheduled_start_time")
        deadline = cleaned_data.get("time_in_deadline")
        expected_out = cleaned_data.get("expected_time_out")
        session_date = cleaned_data.get("date")
        school_year = cleaned_data.get("school_year")
        fee_settings = cleaned_data.get("fee_settings")

        if start_time and deadline and deadline < start_time:
            self.add_error(
                "time_in_deadline",
                "The time-in deadline cannot be earlier than the scheduled start time."
            )

        if start_time and expected_out and expected_out <= start_time:
            self.add_error(
                "expected_time_out",
                "Expected time-out must be later than the scheduled start time."
            )

        if session_date and fee_settings:
            if fee_settings.school_year != school_year:
                self.add_error(
                    "fee_settings",
                    "The selected fee settings must belong to the selected school year."
                )
            elif fee_settings.status != "APPROVED":
                self.add_error(
                    "fee_settings",
                    "Only approved fee settings can be selected."
                )
            elif fee_settings.effective_date > session_date:
                self.add_error(
                    "fee_settings",
                    "The selected fee settings are not yet effective on the attendance date."
                )
            else:
                active_settings = get_active_fee_settings(
                    school_year,
                    session_date
                )

                if not active_settings:
                    self.add_error(
                        "fee_settings",
                        "No approved fee settings are effective for this school year and attendance date."
                    )
                elif active_settings.pk != fee_settings.pk:
                    self.add_error(
                        "fee_settings",
                        "Please select the latest effective approved fee settings for this school year."
                    )

        return cleaned_data


# =====================================================
# ATTENDANCE SESSION REQUEST FORM
# President selects an Adviser-approved School Activity
# =====================================================

class AttendanceSessionRequestForm(forms.ModelForm):

    SCHOOL_YEAR_CHOICES = [
        ("", "Select School Year")
    ] + [
        (f"{year}-{year + 1}", f"{year}-{year + 1}")
        for year in range(2021, 2052)
    ]

    school_year = forms.ChoiceField(
        choices=SCHOOL_YEAR_CHOICES,
        required=True,
        label="School Year",
    )

    school_activity = forms.ModelChoiceField(
        queryset=SchoolActivity.objects.none(),
        required=True,
        label="Approved School Activity",
        empty_label="Select an Approved School Activity",
    )

    class Meta:
        model = AttendanceSessionRequest

        fields = [
            "school_activity",
            "school_year",
            "date",
            "scheduled_start_time",
            "time_in_deadline",
            "expected_time_out",
            "fee_settings",
            "remarks",
        ]

        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_start_time": forms.TimeInput(attrs={"type": "time"}),
            "time_in_deadline": forms.TimeInput(attrs={"type": "time"}),
            "expected_time_out": forms.TimeInput(attrs={"type": "time"}),
            "remarks": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Enter additional remarks",
            }),
        }

        labels = {
            "school_year": "School Year",
            "scheduled_start_time": "Scheduled Start Time",
            "time_in_deadline": "Time-in Deadline",
            "expected_time_out": "Expected Time-out",
            "fee_settings": "Approved Fee Settings",
            "remarks": "Additional Remarks",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        apply_form_control_styles(self)

        self.fields["school_activity"].queryset = (
            SchoolActivity.objects.filter(
                approval_status="APPROVED"
            ).order_by(
                "-start_date",
                "title"
            )
        )

        self.fields["fee_settings"].queryset = FeeSettings.objects.filter(
            status="APPROVED"
        ).order_by(
            "-effective_date",
            "-date_reviewed",
            "-date_proposed"
        )

        self.fields["fee_settings"].empty_label = (
            "Select Approved Fee Settings"
        )

        if self.instance and self.instance.pk:
            if self.instance.school_activity_id:
                self.initial["school_activity"] = (
                    self.instance.school_activity_id
                )

    def clean(self):
        cleaned_data = super().clean()

        activity = cleaned_data.get("school_activity")
        school_year = cleaned_data.get("school_year")
        session_date = cleaned_data.get("date")

        start_time = cleaned_data.get("scheduled_start_time")
        deadline = cleaned_data.get("time_in_deadline")
        expected_out = cleaned_data.get("expected_time_out")

        fee_settings = cleaned_data.get("fee_settings")

        if activity:
            if activity.approval_status != "APPROVED":
                self.add_error(
                    "school_activity",
                    "Only Adviser-approved School Activities can have attendance sessions."
                )

            if activity.school_year != school_year:
                self.add_error(
                    "school_year",
                    "The selected school year must match the School Activity's school year."
                )

            if session_date:
                if not (
                    activity.start_date
                    <= session_date
                    <= activity.end_date
                ):
                    self.add_error(
                        "date",
                        "The attendance session date must fall within the School Activity's approved date range."
                    )

                existing_sessions = AttendanceSession.objects.filter(
                    school_activity=activity,
                    date=session_date,
                )

                if self.instance and self.instance.session_id:
                    existing_sessions = existing_sessions.exclude(
                        pk=self.instance.session_id
                    )

                if existing_sessions.exists():
                    self.add_error(
                        "date",
                        "An attendance session already exists for this School Activity on this date."
                    )

                pending_requests = AttendanceSessionRequest.objects.filter(
                    school_activity=activity,
                    date=session_date,
                    request_type="ADD",
                    approval_status="PENDING",
                )

                if self.instance and self.instance.pk:
                    pending_requests = pending_requests.exclude(
                        pk=self.instance.pk
                    )

                if pending_requests.exists():
                    self.add_error(
                        "date",
                        "An attendance session request for this School Activity and date is already awaiting Adviser approval."
                    )

        if start_time and deadline and deadline < start_time:
            self.add_error(
                "time_in_deadline",
                "The time-in deadline cannot be earlier than the scheduled start time."
            )

        if start_time and expected_out and expected_out <= start_time:
            self.add_error(
                "expected_time_out",
                "Expected time-out must be later than the scheduled start time."
            )

        if session_date and fee_settings:
            if fee_settings.school_year != school_year:
                self.add_error(
                    "fee_settings",
                    "The selected fee settings must belong to the selected school year."
                )

            elif fee_settings.status != "APPROVED":
                self.add_error(
                    "fee_settings",
                    "Only approved fee settings can be selected."
                )

            elif fee_settings.effective_date > session_date:
                self.add_error(
                    "fee_settings",
                    "The selected fee settings are not yet effective on the attendance date."
                )

            else:
                active_settings = get_active_fee_settings(
                    school_year,
                    session_date
                )

                if not active_settings:
                    self.add_error(
                        "fee_settings",
                        "No approved fee settings are effective for this school year and attendance date."
                    )

                elif active_settings.pk != fee_settings.pk:
                    self.add_error(
                        "fee_settings",
                        "Please select the latest effective approved fee settings for this school year."
                    )

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)

        activity = self.cleaned_data["school_activity"]
        instance.school_activity = activity
        instance.title = activity.title

        if commit:
            instance.save()

        return instance


# =====================================================
# MANUAL ATTENDANCE RECORD FORM
# =====================================================

class AttendanceRecordForm(forms.ModelForm):

    member_search = forms.CharField(
        required=True,
        label="Search Student",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter Student ID Number or Student Name",
            "autocomplete": "off",
            "id": "attendance-student-search",
        })
    )

    class Meta:
        model = AttendanceRecord

        fields = [
            "member",
            "remarks",
        ]

        widgets = {
            "member": forms.HiddenInput(),
            "remarks": forms.Textarea(attrs={
                "rows": 2,
                "placeholder": "Optional attendance remarks",
            }),
        }

    def __init__(self, *args, **kwargs):
        self.session = kwargs.pop("session", None)
        super().__init__(*args, **kwargs)

        apply_form_control_styles(self)
        self.fields["member"].queryset = Member.objects.all()

    def clean(self):
        cleaned_data = super().clean()
        member = cleaned_data.get("member")

        if member and self.session:
            existing_record = AttendanceRecord.objects.filter(
                session=self.session,
                member=member
            ).exists()

            if existing_record:
                self.add_error(
                    "member",
                    "This student already has an attendance record for this session."
                )

        return cleaned_data
