from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import tokens
from .forms import ProfileForm, RegisterForm
from .services import can_resend, request_verification

User = get_user_model()


def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        request_verification(user)
        messages.success(
            request,
            f"Welcome! We sent a verification link to {user.email}. Please check your inbox.",
        )
        return redirect("accounts:profile")
    return render(request, "accounts/register.html", {"form": form})


@login_required
def profile(request):
    old_email = request.user.email  # read before the form changes request.user
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        email_changed = user.email.lower() != old_email.lower()
        if email_changed:
            user.email_verified = False
        user.save()
        if email_changed:
            request_verification(user)
            messages.success(
                request, "Profile updated. We sent a verification link to your new email address."
            )
        else:
            messages.success(request, "Profile updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


def verify_email(request, token):
    parsed = tokens.read_token(token)
    user = User.objects.filter(pk=parsed[0]).first() if parsed else None
    if user is None or user.email.lower() != parsed[1].lower():
        messages.error(
            request,
            "This verification link is not valid or has expired. "
            "Log in and ask for a new one from your profile page.",
        )
        return redirect("accounts:login")
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
    messages.success(request, "Your email address is verified. Thank you!")
    return redirect("accounts:profile" if request.user.is_authenticated else "accounts:login")


@login_required
@require_POST
def resend_verification(request):
    user = request.user
    if user.email_verified:
        messages.info(request, "Your email address is already verified.")
    elif not can_resend(user):
        messages.error(
            request, "A link was sent a moment ago. Please wait two minutes before asking again."
        )
    else:
        request_verification(user)
        messages.success(request, f"We sent a new verification link to {user.email}.")
    return redirect("accounts:profile")