"""Prints a fresh Upstox access token (and nothing else) so a pipeline can store it.
Uses the same upstox_totp library as auto_token.py, but never writes a .env file."""
from upstox_totp import UpstoxTOTP

resp = UpstoxTOTP().app_token.get_access_token()
if not (getattr(resp, "success", False) and getattr(resp, "data", None) and resp.data.access_token):
    raise SystemExit("Token generation failed")
print(resp.data.access_token.strip())