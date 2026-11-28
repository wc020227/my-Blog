from django.conf import settings


def site_context(request):
    user = getattr(request, "user", None)
    is_authenticated = bool(user and user.is_authenticated)
    social = getattr(user, "social_account", None) if is_authenticated else None
    is_owner = bool(is_authenticated and user.is_active and user.is_superuser)
    return {
        "github_oauth_enabled": bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET),
        "current_social": social,
        "is_owner": is_owner,
        "can_interact": is_owner or bool(social),
    }
