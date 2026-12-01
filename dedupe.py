"""
Deduplication logic across new_leads.csv, sent.log, and do_not_contact.csv.
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path
from config import NEW_LEADS_CSV, DNC_CSV, SENT_LOG


def clean_domain(domain_or_url: str) -> str:
    """Normalize domain string."""
    d = (domain_or_url or "").strip().lower()
    if "://" in d:
        d = d.split("://")[1]
    d = d.split("/")[0]
    if d.startswith("www."):
        d = d[4:]
    return d


class DedupeIndex:
    def __init__(self):
        self.emails: set[str] = set()
        self.domains: set[str] = set()
        self.dnc_emails: set[str] = set()
        self.dnc_domains_recent: set[str] = set()
        self.sent_emails: set[str] = set()
        self.skipped_domains: set[str] = set()
        self._load_all()

    def _load_all(self):
        # 1. new_leads.csv
        if NEW_LEADS_CSV.exists():
            try:
                with open(NEW_LEADS_CSV, "r", encoding="utf-8", errors="ignore") as f:
                    rdr = csv.DictReader(f)
                    for row in rdr:
                        e = (row.get("email") or "").strip().lower()
                        w = clean_domain(row.get("website") or "")
                        if e:
                            self.emails.add(e)
                        if w:
                            self.domains.add(w)
            except Exception:
                pass

        # 2. sent.log
        if SENT_LOG.exists():
            try:
                with open(SENT_LOG, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        parts = line.strip().split()
                        if len(parts) >= 3:
                            self.sent_emails.add(parts[2].lower())
            except Exception:
                pass

        # 3. do_not_contact.csv
        if DNC_CSV.exists():
            cutoff = (datetime.utcnow() - timedelta(days=60)).isoformat()
            try:
                with open(DNC_CSV, "r", encoding="utf-8", errors="ignore") as f:
                    rdr = csv.DictReader(f)
                    for row in rdr:
                        e = (row.get("email") or "").strip().lower()
                        d = clean_domain(row.get("domain") or "")
                        reason = (row.get("reason") or "").lower()
                        added = (row.get("added_at") or "")
                        if e:
                            self.dnc_emails.add(e)
                        if d and ("contacted" in reason or "bounced" in reason) and added >= cutoff:
                            self.dnc_domains_recent.add(d)
            except Exception:
                pass

    def is_duplicate(self, email: str, domain: str) -> tuple[bool, str]:
        """Check if candidate is duplicate or in DNC/sent."""
        e = (email or "").strip().lower()
        d = clean_domain(domain)

        if e in self.emails:
            return True, f"email {e} already exists in new_leads.csv"
        if e in self.sent_emails:
            return True, f"email {e} already contacted in sent.log"
        if e in self.dnc_emails:
            return True, f"email {e} is in do_not_contact.csv"
        
        if d in self.domains:
            return True, f"domain {d} already exists in new_leads.csv"
        if d in self.dnc_domains_recent:
            return True, f"domain {d} recently contacted/bounced in do_not_contact.csv"
        if d in self.skipped_domains:
            return True, f"domain {d} was skipped earlier (catch-all or failed)"

        return False, "ok"

    def record_skipped_domain(self, domain: str):
        d = clean_domain(domain)
        if d:
            self.skipped_domains.add(d)

    def record_added(self, email: str, domain: str):
        e = (email or "").strip().lower()
        d = clean_domain(domain)
        if e:
            self.emails.add(e)
        if d:
            self.domains.add(d)
