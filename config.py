"""
Configuration and sizing logic for Sapphire Lead Engine.
"""
import os
import json
import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BRAIN_DIR = Path.home() / "sapphire-brain"
PIPELINE_DIR = BRAIN_DIR / "pipeline"
OUTBOX_DIR = BRAIN_DIR / "outbox"
CONFIG_FILE = BRAIN_DIR / "engine_config.json"
NEW_LEADS_CSV = PIPELINE_DIR / "new_leads.csv"
STAGING_CSV = PIPELINE_DIR / "lead_engine_staging.csv"
LINKEDIN_CSV = PIPELINE_DIR / "linkedin_connection_notes.csv"
DNC_CSV = PIPELINE_DIR / "do_not_contact.csv"
SENT_LOG = OUTBOX_DIR / "sent.log"
ACTIVITY_CSV = BRAIN_DIR / "command_center_activity.csv"
OUTBOX_ACTIVITY_CSV = OUTBOX_DIR / "command_center_activity.csv"
VERIFIED_CACHE_FILE = Path.home() / "jinny-sl" / "verified_cache.json"

DHAKA_TZ = ZoneInfo("Asia/Dhaka")

DEFAULT_CONFIG = {
    "dry_run": True,
    "ready_buffer_days": 3,
    "daily_max": 40,
    "timezone": "Asia/Dhaka",
    "inboxes": [
        {
            "email": "sales@example.com",
            "role": "first",
            "active": True,
            "daily_cap": 20,
            "warmup_status": "complete"
        },
        {
            "email": "contact@example.com",
            "role": "first",
            "active": True,
            "daily_cap": 20,
            "warmup_status": "complete"
        },
        {
            "email": "appointments@example.com",
            "role": "followup",
            "active": True,
            "daily_cap": 0,
            "warmup_status": "reserved_followups"
        }
    ],
    "niche_schedule": {
        "0": "pain relief and recovery",
        "1": "pet health and pet nutrition",
        "2": "postpartum and women's health",
        "3": "senior care and joint mobility",
        "4": "supplements, men's health, or direct-response"
    },
    "candidate_multiplier": 4,
    "rules": {
        "decision_maker_titles_only": True,
        "banned_titles": [
            "director", "vp", "vice president", "general manager", "gm",
            "cro", "cmo", "head of growth"
        ],
        "millionverifier_ok_only": True,
        "quarantine_catch_all": True,
        "no_banned_words": True,
        "no_dashes_in_text": True
    }
}


def load_env_in_memory() -> dict:
    """Load ~/.sapphire_env safely in memory without writing or printing secrets."""
    env_vars = {}
    env_path = Path.home() / ".sapphire_env"
    if env_path.exists():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("export "):
                        line = line[7:].strip()
                    if "=" in line:
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip().strip("'\"")
                        env_vars[k] = v
        except Exception:
            pass
    return env_vars


def get_config() -> dict:
    """Load engine_config.json or create default if missing."""
    if not CONFIG_FILE.exists():
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return DEFAULT_CONFIG


def get_current_ready_count() -> int:
    """Count rows in new_leads.csv where status==ready and variant contains valid."""
    if not NEW_LEADS_CSV.exists():
        return 0
    count = 0
    try:
        with open(NEW_LEADS_CSV, "r", encoding="utf-8", errors="ignore") as f:
            rdr = csv.DictReader(f)
            for row in rdr:
                status = (row.get("status") or "").strip().lower()
                variant = (row.get("variant") or "").strip().lower()
                if status == "ready" and "valid" in variant:
                    count += 1
    except Exception:
        pass
    return count


def get_max_sl_id() -> int:
    """Find maximum SL id number across all existing rows."""
    max_id = 0
    if not NEW_LEADS_CSV.exists():
        return 0
    try:
        with open(NEW_LEADS_CSV, "r", encoding="utf-8", errors="ignore") as f:
            rdr = csv.DictReader(f)
            for row in rdr:
                lead_id = (row.get("lead_id") or "").strip()
                if lead_id.startswith("SL-"):
                    try:
                        num = int(lead_id.replace("SL-", ""))
                        if num > max_id:
                            max_id = num
                    except ValueError:
                        pass
    except Exception:
        pass
    return max_id


def compute_target() -> dict:
    """Compute target_new_ready and buffer metrics."""
    cfg = get_config()
    inboxes = cfg.get("inboxes", [])
    planned_daily_sends = sum(
        ib.get("daily_cap", 0)
        for ib in inboxes
        if ib.get("active") and ib.get("role") == "first"
    )
    buffer_days = cfg.get("ready_buffer_days", 3)
    target_buffer = planned_daily_sends * buffer_days
    current_ready = get_current_ready_count()
    target_new_ready = max(0, target_buffer - current_ready)
    
    # Calculate runway in days
    runway_days = round(current_ready / planned_daily_sends, 1) if planned_daily_sends > 0 else 0.0

    now_dhaka = datetime.now(DHAKA_TZ)
    weekday = now_dhaka.weekday()  # 0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri, 5=Sat, 6=Sun
    niche_sched = cfg.get("niche_schedule", DEFAULT_CONFIG["niche_schedule"])
    current_niche = niche_sched.get(str(weekday), "consumer health and wellness")

    return {
        "planned_daily_sends": planned_daily_sends,
        "ready_buffer_days": buffer_days,
        "target_buffer": target_buffer,
        "current_ready_rows": current_ready,
        "target_new_ready": target_new_ready,
        "runway_days": runway_days,
        "now_dhaka": now_dhaka,
        "weekday": weekday,
        "niche": current_niche,
        "dry_run": cfg.get("dry_run", True),
        "next_sl_id": get_max_sl_id() + 1
    }
