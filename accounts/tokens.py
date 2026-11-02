from django.core import signing

SALT = "accounts.email-verification"
MAX_AGE = 60 * 60 * 24 * 3  # links work for 3 days


def make_token(user):
    return signing.dumps({"uid": user.pk, "email": user.email}, salt=SALT)


def read_token(token):
    """Return (user id, email) or None when the token is forged or too old."""
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        return data["uid"], data["email"]
    except (signing.BadSignature, KeyError, TypeError):
        return None