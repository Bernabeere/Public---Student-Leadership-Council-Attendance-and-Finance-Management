
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import (
    authenticate,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.models import Group, User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.cache import cache
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import AccountCreationForm, AccountEditForm
from .permissions import group_required

# SLC APPROVAL MODELS
from slc_members.models import (
    FeeSettings,
    AttendanceSessionRequest,
    ContributionEventRequest,
)


# LOGIN
MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCK_SECONDS = 5 * 60


def _login_throttle_key(request, username):
    client_ip = request.META.get("REMOTE_ADDR", "unknown")
    return f"slc-login-failures:{client_ip}:{username.lower()}"


def _safe_next_url(request, candidate):
    """Only follow a ?next= address that stays on this website."""

    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate

    return ""


def login_view(request):
    # People who are already signed in go straight to the dashboard.
    if request.user.is_authenticated:
        return redirect("dashboard")

    next_url = _safe_next_url(
        request,
        request.POST.get("next") or request.GET.get("next", "")
    )

    context = {"next": next_url}

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")

        throttle_key = _login_throttle_key(request, username)
        failures = cache.get(throttle_key, 0)

        context["username"] = username

        # Too many wrong attempts: temporarily block further tries.
        if failures >= MAX_LOGIN_ATTEMPTS:
            context["error"] = (
                "Too many failed sign-in attempts. "
                "Please wait a few minutes and try again."
            )
            context["locked"] = True

            return render(request, "index.html", context, status=429)

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            cache.delete(throttle_key)
            login(request, user)

            return redirect(next_url or "dashboard")

        # A deactivated account with the CORRECT password gets a clear
        # message instead of "invalid username or password". The password
        # must be right so that nobody can use this page to find out which
        # usernames exist or which are inactive.
        inactive_account = User.objects.filter(
            username=username,
            is_active=False,
        ).first()

        if inactive_account is not None and inactive_account.check_password(
            password
        ):
            context["error"] = (
                "Inactive Account, please contact the administrator."
            )
            context["inactive"] = True

            return render(request, "index.html", context)

        failures += 1
        cache.set(throttle_key, failures, LOGIN_LOCK_SECONDS)

        remaining = MAX_LOGIN_ATTEMPTS - failures

        if remaining > 0:
            context["error"] = (
                "Invalid username or password. "
                f"{remaining} attempt(s) left before a short lock."
            )
        else:
            context["error"] = (
                "Too many failed sign-in attempts. "
                "Please wait a few minutes and try again."
            )
            context["locked"] = True

        return render(request, "index.html", context)

    return render(request, "index.html", context)


# DASHBOARD
@login_required
def dashboard_view(request):

    # COUNT PENDING FEE PROPOSALS
    pending_fee_proposals_count = FeeSettings.objects.filter(
        status="PENDING"
    ).count()

    # COUNT PENDING CONTRIBUTION EVENT PROPOSALS
    pending_contribution_proposals_count = ContributionEventRequest.objects.filter(
        approval_status="PENDING"
    ).count()

    # COUNT PENDING ATTENDANCE SESSION APPROVALS
    pending_attendance_approvals_count = AttendanceSessionRequest.objects.filter(
        approval_status="PENDING"
    ).count()

    context = {
        "pending_fee_proposals_count": pending_fee_proposals_count,
        "pending_contribution_proposals_count": pending_contribution_proposals_count,
        "pending_attendance_approvals_count": pending_attendance_approvals_count,
    }

    return render(
        request,
        "dashboard.html",
        context
    )


# LOGOUT
def logout_view(request):
    if request.method == "POST":
        logout(request)
        return redirect("login")

    return redirect("dashboard")


# ACCOUNT MANAGEMENT
@login_required
@group_required("Administrator")
def account_list(request):

    accounts = User.objects.filter(
        is_superuser=False
    ).prefetch_related(
        "groups"
    ).order_by("username")

    context = {
        "accounts": accounts,
        "active_accounts_count": accounts.filter(
            is_active=True
        ).count(),
        "roles": Group.objects.order_by("name"),
    }

    return render(
        request,
        "accounts.html",
        context
    )


# ADD ACCOUNT
@login_required
@group_required("Administrator")
def add_account(request):

    if request.method == "POST":
        form = AccountCreationForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "User account successfully created!"
            )

            return redirect("account_list")

    else:
        form = AccountCreationForm()

    return render(
        request,
        "add_account.html",
        {
            "form": form
        }
    )


# EDIT ACCOUNT
@login_required
@group_required("Administrator")
def edit_account(request, user_id):

    account = get_object_or_404(
        User,
        id=user_id,
        is_superuser=False
    )

    # Administrators cannot deactivate or demote their own account,
    # which would lock them out of account management.
    editing_self = account.pk == request.user.pk

    if request.method == "POST":
        form = AccountEditForm(
            request.POST,
            instance=account,
            lock_role_and_status=editing_self
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "User account successfully updated!"
            )

            return redirect("account_list")

    else:
        form = AccountEditForm(
            instance=account,
            lock_role_and_status=editing_self
        )

    return render(
        request,
        "edit_account.html",
        {
            "form": form,
            "account": account,
            "editing_self": editing_self,
        }
    )


# ADMINISTRATOR RESET OF ANOTHER USER'S PASSWORD
@login_required
@group_required("Administrator")
def reset_account_password(request, user_id):

    account = get_object_or_404(
        User,
        id=user_id,
        is_superuser=False
    )

    if request.method == "POST":
        form = SetPasswordForm(account, request.POST)

        if form.is_valid():
            form.save()

            if account.pk == request.user.pk:
                update_session_auth_hash(request, account)

            messages.success(
                request,
                f"The password for {account.username} was reset successfully."
            )

            return redirect("account_list")

    else:
        form = SetPasswordForm(account)

    return render(
        request,
        "reset_account_password.html",
        {
            "form": form,
            "account": account,
        }
    )


# EVERY SIGNED-IN USER CAN CHANGE THEIR OWN PASSWORD
@login_required
def change_password(request):

    if request.method == "POST":
        form = PasswordChangeForm(request.user, request.POST)

        if form.is_valid():
            user = form.save()

            # Keep the person signed in after changing the password.
            update_session_auth_hash(request, user)

            messages.success(
                request,
                "Your password was changed successfully."
            )

            return redirect("dashboard")

    else:
        form = PasswordChangeForm(request.user)

    return render(
        request,
        "change_password.html",
        {"form": form}
    )
