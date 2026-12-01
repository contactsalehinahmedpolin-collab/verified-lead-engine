"""
Safe storage, locking, backup, and activity logging for Sapphire Lead Engine.
"""
import os
import csv
import fcntl
import time
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from config import (
    DHAKA_TZ, NEW_LEADS_CSV, STAGING_CSV, LINKEDIN_CSV,
    ACTIVITY_CSV, OUTBOX_ACTIVITY_CSV, OUTBOX_DIR
)

LOCK_PATH = "/tmp/jinny_sender.lock"

CSV_HEADERS = [
    "lead_id", "brand", "website", "niche", "first", "last",
    "title", "email", "tz", "linkedin_url", "fact", "fact_source",
    "pain", "material", "topic", "first_line", "free_idea",
    "variant", "owner", "status", "claimed_at", "inbox"
]

LINKEDIN_HEADERS = [
    "lead_id", "first", "last", "brand", "linkedin_url", "note", "added_at_dhaka"
]


class FileLock:
    def __init__(self, path: str = LOCK_PATH, timeout: int = 15):
        self.path = path
        self.timeout = timeout
        self.f = None

    def __enter__(self):
        start = time.time()
        self.f = open(self.path, "w")
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except (IOError, BlockingIOError):
                if time.time() - start > self.timeout:
                    self.f.close()
                    raise TimeoutError(f"Could not acquire lock on {self.path} within {self.timeout}s")
                time.sleep(1)

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.f:
            try:
                fcntl.flock(self.f, fcntl.LOCK_UN)
            except Exception:
                pass
            self.f.close()


def backup_new_leads() -> str:
    """Create timestamped backup of new_leads.csv in Asia/Dhaka time."""
    if not NEW_LEADS_CSV.exists():
        return ""
    now_dhaka = datetime.now(DHAKA_TZ)
    timestamp = now_dhaka.strftime("%Y-%m-%d-%H%M")
    backup_path = NEW_LEADS_CSV.parent / f"new_leads.bak-{timestamp}.csv"
    shutil.copy2(NEW_LEADS_CSV, backup_path)
    return str(backup_path)


def write_staging_leads(leads: list[dict]):
    """Write verified leads to pipeline/lead_engine_staging.csv."""
    STAGING_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(STAGING_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction="ignore")
        w.writeheader()
        w.writerows(leads)


def append_live_leads(leads: list[dict]) -> str:
    """Append verified leads to pipeline/new_leads.csv under lock after backup."""
    if not leads:
        return ""
    with FileLock():
        backup_path = backup_new_leads()
        file_exists = NEW_LEADS_CSV.exists()
        with open(NEW_LEADS_CSV, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction="ignore")
            if not file_exists:
                w.writeheader()
            w.writerows(leads)
        return backup_path


def append_linkedin_notes(notes: list[dict]):
    """Append connection notes to pipeline/linkedin_connection_notes.csv."""
    if not notes:
        return
    LINKEDIN_CSV.parent.mkdir(parents=True, exist_ok=True)
    file_exists = LINKEDIN_CSV.exists()
    with open(LINKEDIN_CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LINKEDIN_HEADERS, extrasaction="ignore")
        if not file_exists:
            w.writeheader()
        w.writerows(notes)


def log_command_center_activity(event: str, count: int, details: str):
    """
    Append to ~/sapphire-brain/command_center_activity.csv:
    timestamp_dhaka,agent,event,count,details
    """
    now_dhaka = datetime.now(DHAKA_TZ)
    timestamp_dhaka = now_dhaka.strftime("%Y-%m-%d %H:%M:%S")
    file_exists = ACTIVITY_CSV.exists()
    ACTIVITY_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(ACTIVITY_CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if not file_exists:
            w.writerow(["timestamp_dhaka", "agent", "event", "count", "details"])
        w.writerow([timestamp_dhaka, "OpenBot lead engine", event, count, details])


def log_outbox_activity(leads: list[dict], note_text: str):
    """
    Append to ~/sapphire-brain/outbox/command_center_activity.csv:
    timestamp_dhaka,timestamp_utc,agent,channel,action,inbox,lead_id,brand,person,email,linkedin_url,subject,notes
    """
    now_dhaka = datetime.now(DHAKA_TZ)
    timestamp_dhaka = now_dhaka.strftime("%Y-%m-%d %H:%M:%S")
    timestamp_utc = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    file_exists = OUTBOX_ACTIVITY_CSV.exists()
    OUTBOX_ACTIVITY_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTBOX_ACTIVITY_CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if not file_exists:
            w.writerow([
                "timestamp_dhaka", "timestamp_utc", "agent", "channel",
                "action", "inbox", "lead_id", "brand", "person",
                "email", "linkedin_url", "subject", "notes"
            ])
        if not leads:
            w.writerow([
                timestamp_dhaka, timestamp_utc, "antigravity", "email",
                "lead_engine_run", "", "", "", "", "", "", "",
                f"Lead engine run: {note_text}"
            ])
        else:
            for ld in leads:
                person = f"{ld.get('first', '')} {ld.get('last', '')}".strip()
                subject = f"{ld.get('first', '').lower()}, {ld.get('topic', '').lower()}"
                w.writerow([
                    timestamp_dhaka, timestamp_utc, "antigravity", "email",
                    "lead_engine_run", "", ld.get("lead_id", ""), ld.get("brand", ""),
                    person, ld.get("email", ""), ld.get("linkedin_url", ""),
                    subject, f"Lead engine staged: {note_text}"
                ])


def write_daily_summary(
    metrics: dict,
    verified_leads: list[dict],
    skips: list[dict],
    soft_maybe: list[dict]
) -> str:
    """Generate daily run markdown summary in outbox/lead_engine_daily_YYYY-MM-DD.md."""
    now_dhaka = datetime.now(DHAKA_TZ)
    date_str = now_dhaka.strftime("%Y-%m-%d")
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = OUTBOX_DIR / f"lead_engine_daily_{date_str}.md"

    md = []
    md.append(f"# Sapphire Lead Engine Daily Summary: {date_str} (Asia/Dhaka)")
    md.append("")
    md.append("## Target Formula & Buffer Metrics")
    md.append(f"- **Planned Daily Sends**: {metrics['planned_daily_sends']} first emails/day (sales: 20, contact: 20)")
    md.append(f"- **Ready Buffer Floor**: {metrics['ready_buffer_days']} days ({metrics['target_buffer']} leads)")
    md.append(f"- **Current Ready Rows**: {metrics['current_ready_rows']} leads")
    md.append(f"- **Target New Ready**: {metrics['target_new_ready']} leads needed")
    md.append(f"- **Current Runway**: {metrics['runway_days']} days")
    md.append(f"- **Daily Niche**: {metrics['niche']}")
    md.append(f"- **Dry Run Mode**: `{metrics['dry_run']}`")
    md.append("")

    md.append("## Sourced & Verified Leads")
    if verified_leads:
        md.append(f"Found and verified **{len(verified_leads)}** qualified leads (MillionVerifier ok + good):")
        md.append("")
        md.append("| Lead ID | Brand | Founder | Title | Email | Timezone | Status |")
        md.append("|---|---|---|---|---|---|---|")
        for ld in verified_leads:
            name = f"{ld.get('first', '')} {ld.get('last', '')}".strip()
            md.append(f"| {ld.get('lead_id')} | {ld.get('brand')} | {name} | {ld.get('title')} | {ld.get('email')} | {ld.get('tz')} | {ld.get('status')} |")
    else:
        md.append("No new leads were added in this run.")
    md.append("")

    md.append("## Skipped Candidates & Gating Reasons")
    if skips:
        for sk in skips:
            md.append(f"- **{sk.get('brand', 'Unknown')}** ({sk.get('email', sk.get('domain', ''))}): {sk.get('reason')}")
    else:
        md.append("No candidates were rejected during verification.")
    md.append("")

    if soft_maybe:
        md.append("## Soft-Maybe Brands (13-26 staff)")
        for sm in soft_maybe:
            md.append(f"- **{sm.get('brand')}**: {sm.get('note')}")
        md.append("")

    md.append("## Next Steps")
    if metrics["dry_run"]:
        md.append("- Verified leads staged in `~/sapphire-brain/pipeline/lead_engine_staging.csv`.")
        md.append("- Awaiting approval from Polin before appending to `new_leads.csv`.")
    else:
        md.append("- Leads appended to `~/sapphire-brain/pipeline/new_leads.csv`.")

    content = "\n".join(md) + "\n"
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(content)
    return str(summary_path)
