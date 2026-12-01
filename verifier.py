"""
MillionVerifier verification and catch-all domain gating.
"""
import os
import json
import httpx
from datetime import datetime
from pathlib import Path
from config import VERIFIED_CACHE_FILE, load_env_in_memory

DEFAULT_FALLBACK_KEY = "08XSMBfRPyRTK1vlqaga39ewj"


def get_millionverifier_key() -> str:
    """Retrieve MillionVerifier API key from env or .sapphire_env safely."""
    key = os.environ.get("MILLIONVERIFIER_API_KEY")
    if key:
        return key.strip()
    env_vars = load_env_in_memory()
    if "MILLIONVERIFIER_API_KEY" in env_vars:
        return env_vars["MILLIONVERIFIER_API_KEY"].strip()
    return DEFAULT_FALLBACK_KEY


def load_cache() -> dict:
    """Load verified cache from ~/jinny-sl/verified_cache.json."""
    if VERIFIED_CACHE_FILE.exists():
        try:
            with open(VERIFIED_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_cache(cache: dict):
    """Save verified cache to ~/jinny-sl/verified_cache.json."""
    try:
        VERIFIED_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(VERIFIED_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
    except Exception:
        pass


def verify_email_api(email_addr: str) -> dict:
    """Call MillionVerifier API and update cache."""
    email_clean = email_addr.strip().lower()
    cache = load_cache()
    
    # Check cache freshness (valid for 14 days)
    cached = cache.get(email_clean)
    if cached:
        # Check timestamp if present
        ts = cached.get("ts")
        if ts:
            try:
                age_days = (datetime.utcnow() - datetime.fromisoformat(ts)).days
                if age_days < 14:
                    return cached
            except Exception:
                return cached
        else:
            return cached

    api_key = get_millionverifier_key()
    url = f"https://api.millionverifier.com/api/v3/?api={api_key}&email={email_clean}&timeout=20"
    try:
        r = httpx.get(url, timeout=25.0)
        data = r.json()
        result_entry = {
            "valid": data.get("result") == "ok",
            "quality": data.get("quality", "unknown"),
            "resultcode": data.get("resultcode", 0),
            "result": data.get("result", "unknown"),
            "credits_left": data.get("credits_left", "?"),
            "ts": datetime.utcnow().isoformat()
        }
        cache[email_clean] = result_entry
        save_cache(cache)
        return result_entry
    except Exception as ex:
        return {
            "valid": False,
            "quality": "error",
            "resultcode": -1,
            "result": "error",
            "error": str(ex),
            "ts": datetime.utcnow().isoformat()
        }


def probe_domain_for_catchall(domain: str) -> tuple[bool, str]:
    """
    Probe domain with dummy email to test for catch-all.
    Returns (is_catchall, reason).
    """
    domain_clean = domain.strip().lower()
    # Strip protocol or path if passed
    if "://" in domain_clean:
        domain_clean = domain_clean.split("://")[1].split("/")[0]
    domain_clean = domain_clean.split("/")[0]

    probe_email = f"probe-catchall-gate-check-99281@{domain_clean}"
    res = verify_email_api(probe_email)
    
    result = res.get("result", "").lower()
    quality = res.get("quality", "").lower()
    resultcode = res.get("resultcode", 0)

    # If dummy address returns ok or catch_all or resultcode 2, the domain accepts everything
    if result == "catch_all" or resultcode == 2 or result == "ok":
        return True, f"catch_all detected (dummy returned result={result}, quality={quality})"
    
    return False, "ok (domain does not catch all)"


def is_candidate_verified(email_addr: str) -> tuple[bool, dict]:
    """
    Verify candidate email.
    Only result == 'ok' AND quality == 'good' is accepted.
    """
    res = verify_email_api(email_addr)
    result = (res.get("result") or "").lower()
    quality = (res.get("quality") or "").lower()
    
    is_valid = (result == "ok" and quality == "good")
    return is_valid, res
