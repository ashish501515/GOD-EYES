from pathlib import Path
from upstox_totp import UpstoxTOTP

ENV_PATH = Path(__file__).resolve().parent / ".env"

def upsert_env_token(token: str) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    out, replaced = [], False
    for ln in lines:
        if ln.startswith("UPSTOX_ACCESS_TOKEN="):
            out.append(f"UPSTOX_ACCESS_TOKEN={token}")
            replaced = True
        else:
            out.append(ln)
    if not replaced:
        out.append(f"UPSTOX_ACCESS_TOKEN={token}")
    ENV_PATH.write_text("\n".join(out) + "\n", encoding="utf-8")

def main() -> None:
    upx = UpstoxTOTP()
    resp = upx.app_token.get_access_token()
    if not (getattr(resp, "success", False) and getattr(resp, "data", None) and resp.data.access_token):
        raise SystemExit(f"Token generation failed: {getattr(resp, 'error', resp)}")
    token = resp.data.access_token.strip()
    upsert_env_token(token)
    print("UPSTOX_TOKEN_UPDATED")

if __name__ == "__main__":
    main()
