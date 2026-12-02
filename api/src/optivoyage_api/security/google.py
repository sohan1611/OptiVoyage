"""Verification for identity credentials issued by Google Identity Services."""

import jwt

from optivoyage_api.errors import ProblemError

GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_ISSUERS = ("accounts.google.com", "https://accounts.google.com")


def invalid_google_credential() -> ProblemError:
    """Return a generic challenge without including credential data."""
    return ProblemError(401, "Unauthorized", "Sign in with a valid Google credential.")


class GoogleVerifier:
    """Verify Google ID tokens using a cached JWKS with refresh on a new key ID."""

    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self.keys = jwt.PyJWKClient(GOOGLE_JWKS_URL, timeout=5, cooldown_duration=0)

    def verify(self, credential: str) -> tuple[str, str]:
        """Return the verified subject and email for the configured web client ID."""
        try:
            header = jwt.get_unverified_header(credential)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
                raise invalid_google_credential()
            key = self.keys.get_signing_key(kid)
            claims = jwt.decode(
                credential,
                key,
                algorithms=["RS256"],
                audience=self.client_id,
                issuer=_ISSUERS,
                leeway=30,
                options={
                    "require": ["aud", "iss", "exp", "iat", "sub", "email", "email_verified"],
                    "strict_aud": True,
                },
            )
            subject, email = claims["sub"], claims["email"]
            if (
                not isinstance(subject, str)
                or not subject.strip()
                or len(subject) > 255
                or not isinstance(email, str)
                or claims["email_verified"] is not True
            ):
                raise invalid_google_credential()
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
            raise invalid_google_credential() from None
        return subject, email
