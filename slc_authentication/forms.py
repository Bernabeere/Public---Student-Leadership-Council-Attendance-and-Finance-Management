
from django import forms
from django.contrib.auth.models import User, Group
from django.contrib.auth.forms import UserCreationForm


# AVAILABLE SLC USER ROLES
def get_available_roles():
    return Group.objects.filter(
        name__in=[
            "Administrator",
            "President",
            "Adviser",
            "Treasurer",
            "SLC Officer",
        ]
    ).order_by("name")


# CREATE USER ACCOUNT
class AccountCreationForm(UserCreationForm):

    first_name = forms.CharField(
        max_length=150,
        required=True,
        label="First Name"
    )

    last_name = forms.CharField(
        max_length=150,
        required=True,
        label="Last Name"
    )

    email = forms.EmailField(
        required=False,
        label="Email Address"
    )

    group = forms.ModelChoiceField(
        queryset=get_available_roles(),
        required=True,
        label="Assign Role",
        empty_label="Select User Role"
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "group",
            "password1",
            "password2",
        ]

    def save(self, commit=True):
        user = super().save(commit=False)

        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]

        if commit:
            user.save()
            user.groups.set([self.cleaned_data["group"]])

        return user


# EDIT USER ACCOUNT
class AccountEditForm(forms.ModelForm):

    group = forms.ModelChoiceField(
        queryset=get_available_roles(),
        required=True,
        label="Assign Role",
        empty_label="Select User Role"
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "is_active",
            "group",
        ]

    def __init__(self, *args, **kwargs):
        lock_role_and_status = kwargs.pop("lock_role_and_status", False)

        super().__init__(*args, **kwargs)

        if self.instance.pk:
            self.fields["group"].initial = (
                self.instance.groups.filter(
                    name__in=[
                        "Administrator",
                        "President",
                        "Adviser",
                        "Treasurer",
                        "SLC Officer",
                    ]
                ).first()
            )

        # Disabled fields ignore submitted data and keep their saved value.
        if lock_role_and_status:
            self.fields["group"].disabled = True
            self.fields["is_active"].disabled = True

    def save(self, commit=True):
        user = super().save(commit=False)

        if commit:
            user.save()
            user.groups.set([self.cleaned_data["group"]])

        return user
