"""Google OpenID Connect web-server flow for a system browser."""

import os
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import HTTPException

GOOGLE_ISSUER = "https://accounts.google.com"
GOOGLE_AUTHORIZATION = GOOGLE_ISSUER + "/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_KEYS = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=5)
CALLBACK_PATH = "/auth/google/callback"


@dataclass(frozen=True)
class GoogleConfig:
    client_id: str
    client_secret: str
    redirect_uri: str

    def authorization_url(self, *, state: str, nonce: str, challenge: str) -> str:
        return GOOGLE_AUTHORIZATION + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect_uri,
            "response_type": "code", "scope": "openid email", "state": state,
            "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256",
            "access_type": "online", "prompt": "select_account",
        })


def google_config() -> GoogleConfig:
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
    redirect = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
    try:
        uri = urlsplit(redirect)
        valid_redirect = (uri.scheme == "https" and uri.hostname and uri.username is None
                          and uri.path == CALLBACK_PATH and not uri.query and not uri.fragment)
    except ValueError:
        valid_redirect = False
    if not client_id.endswith(".apps.googleusercontent.com") or not secret or not valid_redirect:
        raise HTTPException(503, "Google sign-in is not configured.")
    return GoogleConfig(client_id, secret, redirect)


def exchange_google_code(config: GoogleConfig, code: str, verifier: str) -> dict:
    try:
        response = httpx.post(GOOGLE_TOKEN, data={
            "code": code, "code_verifier": verifier, "grant_type": "authorization_code",
            "client_id": config.client_id, "client_secret": config.client_secret,
            "redirect_uri": config.redirect_uri,
        }, timeout=8, follow_redirects=False)
        if response.status_code == 400:
            raise HTTPException(400, "Invalid Google credentials.")
        response.raise_for_status()
        token = response.json()["id_token"]
        if not isinstance(token, str) or len(token) > 16000:
            raise ValueError()
        # Verify the algorithm before requesting a key. The JWKS origin is fixed.
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise ValueError()
        signing_key = GOOGLE_KEYS.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, signing_key.key, algorithms=["RS256"], audience=config.client_id,
            issuer=[GOOGLE_ISSUER, "accounts.google.com"],
            options={"require": ["iss", "aud", "exp", "iat", "sub", "nonce"], "strict_aud": True},
        )
        if claims.get("azp", config.client_id) != config.client_id:
            raise ValueError()
        return claims
    except (httpx.HTTPError, jwt.PyJWKClientConnectionError):
        raise HTTPException(503, "Google is temporarily unavailable.") from None
    except (KeyError, TypeError, ValueError, jwt.PyJWTError):
        raise HTTPException(400, "Invalid Google credentials.") from None
