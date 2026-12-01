#!/usr/bin/env python3
"""
Sapphire Lead — Verified Lead Engine Controller
Automates weekday sourcing of verified founder leads across ICP niches.
"""
import sys
import argparse
from config import compute_target, get_config
from dedupe import DedupeIndex
from verifier import is_candidate_verified, probe_domain_for_catchall
from validator import validate_lead_row, validate_linkedin_note
from storage import (
    write_staging_leads, append_live_leads, append_linkedin_notes,
    log_command_center_activity, log_outbox_activity, write_daily_summary
)


def run_status():
    """Print current engine status, buffer health, and runway."""
    metrics = compute_target()
    print("=" * 60)
    print(" Sapphire Lead Engine — Status Check (Asia/Dhaka)")
    print("=" * 60)
    print(f" Current Time (Dhaka) : {metrics['now_dhaka'].strftime('%Y-%m-%d %H:%M:%S')}")
    print(f" Daily Niche          : {metrics['niche']} (Weekday {metrics['weekday']})")
    print(f" Active First Inboxes : 2 (sales, contact @ 20/day each)")
    print(f" Planned Daily Sends  : {metrics['planned_daily_sends']} first emails/day")
    print(f" Ready Buffer Floor   : {metrics['ready_buffer_days']} days ({metrics['target_buffer']} leads required)")
    print(f" Current Ready Rows   : {metrics['current_ready_rows']} leads (ready + valid)")
    print(f" Ready Runway         : {metrics['runway_days']} days")
    print(f" Target New Ready     : {metrics['target_new_ready']} leads needed")
    print(f" Next Free SL- ID     : SL-{metrics['next_sl_id']:03d}")
    print(f" Dry Run Mode         : {metrics['dry_run']}")
    print("=" * 60)
    return metrics


def stage_verified_leads(candidate_leads: list[dict], candidate_notes: list[dict], dry_run: bool = True):
    """
    Process candidate leads through strict verification, deduplication, and validation,
    then stage or live-append.
    """
    metrics = compute_target()
    target_needed = metrics["target_new_ready"]
    
    dedupe = DedupeIndex()
    verified_leads = []
    verified_notes = []
    skips = []
    soft_maybe = []

    print(f"[Lead Engine] Target needed: {target_needed} leads | Dry Run: {dry_run}")

    current_sl_num = metrics["next_sl_id"]

    for idx, cand in enumerate(candidate_leads):
        if len(verified_leads) >= target_needed and target_needed > 0:
            print(f"[Lead Engine] Reached target of {target_needed} verified leads.")
            break

        brand = cand.get("brand", "Unknown")
        email = cand.get("email", "").strip().lower()
        domain = cand.get("website", "").strip().lower()

        # 1. Deduplication
        is_dup, dup_msg = dedupe.is_duplicate(email, domain)
        if is_dup:
            print(f"[Skip] {brand} ({email}): {dup_msg}")
            skips.append({"brand": brand, "email": email, "domain": domain, "reason": dup_msg})
            continue

        # 2. Catch-all domain probe
        is_catchall, catchall_msg = probe_domain_for_catchall(domain)
        if is_catchall:
            print(f"[Skip] {brand} domain {domain} rejected: {catchall_msg}")
            dedupe.record_skipped_domain(domain)
            skips.append({"brand": brand, "email": email, "domain": domain, "reason": catchall_msg})
            continue

        # 3. MillionVerifier candidate verification
        is_valid, mv_res = is_candidate_verified(email)
        if not is_valid:
            reason = f"MillionVerifier rejected: result={mv_res.get('result')}, quality={mv_res.get('quality')}"
            print(f"[Skip] {brand} ({email}): {reason}")
            skips.append({"brand": brand, "email": email, "domain": domain, "reason": reason})
            continue

        # 4. Format and Validate
        cand["lead_id"] = f"SL-{current_sl_num:03d}"
        current_sl_num += 1

        is_valid_row, row_errors = validate_lead_row(cand)
        if not is_valid_row:
            reason = f"Validation failed: {', '.join(row_errors)}"
            print(f"[Skip] {brand} ({email}): {reason}")
            skips.append({"brand": brand, "email": email, "domain": domain, "reason": reason})
            continue

        # Check corresponding LinkedIn note
        matched_note = None
        for cn in candidate_notes:
            if cn.get("brand") == brand:
                matched_note = cn
                break
        
        if matched_note:
            matched_note["lead_id"] = cand["lead_id"]
            matched_note["first"] = cand["first"]
            matched_note["last"] = cand["last"]
            matched_note["linkedin_url"] = cand.get("linkedin_url", "unknown")
            matched_note["added_at_dhaka"] = metrics["now_dhaka"].strftime("%Y-%m-%d %H:%M:%S")
            ok_note, note_err = validate_linkedin_note(matched_note.get("note", ""))
            if ok_note:
                verified_notes.append(matched_note)
            else:
                print(f"[Warning] Note for {brand} invalid: {note_err}")

        verified_leads.append(cand)
        dedupe.record_added(email, domain)
        print(f"[Verified & Staged] {cand['lead_id']} | {brand} | {cand['first']} {cand['last']} | {email}")

    # Output according to dry-run
    if dry_run:
        write_staging_leads(verified_leads)
        append_linkedin_notes(verified_notes)
        log_command_center_activity(
            event="leads_staged_dry_run",
            count=len(verified_leads),
            details=f"niche={metrics['niche']}, skips={len(skips)}, next_sl=SL-{current_sl_num:03d}"
        )
        log_outbox_activity(verified_leads, f"Dry-run staged {len(verified_leads)} leads in lead_engine_staging.csv")
        summary_path = write_daily_summary(metrics, verified_leads, skips, soft_maybe)
        print(f"\n[Done] Staged {len(verified_leads)} leads in pipeline/lead_engine_staging.csv")
        print(f"[Daily Summary] {summary_path}")
    else:
        backup_path = append_live_leads(verified_leads)
        append_linkedin_notes(verified_notes)
        log_command_center_activity(
            event="leads_added",
            count=len(verified_leads),
            details=f"niche={metrics['niche']}, skips={len(skips)}, next_sl=SL-{current_sl_num:03d}"
        )
        log_outbox_activity(verified_leads, f"Live appended {len(verified_leads)} leads to new_leads.csv")
        summary_path = write_daily_summary(metrics, verified_leads, skips, soft_maybe)
        print(f"\n[Done] Appended {len(verified_leads)} leads to pipeline/new_leads.csv (Backup: {backup_path})")
        print(f"[Daily Summary] {summary_path}")

    return verified_leads, skips


def main():
    parser = argparse.ArgumentParser(description="Sapphire Lead Verified Lead Engine")
    parser.add_argument("--status", action="store_true", help="Show current buffer health and runway")
    parser.add_argument("--live", action="store_true", help="Execute live append (only if approved)")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Execute dry-run staging (default)")
    args = parser.parse_args()

    cfg = get_config()
    is_live = args.live and not cfg.get("dry_run", True)

    if args.status:
        run_status()
        return

    metrics = compute_target()
    if metrics["target_new_ready"] == 0:
        print(f"[Lead Engine] Queue is healthy. Current ready rows: {metrics['current_ready_rows']} >= target buffer {metrics['target_buffer']}.")
        log_command_center_activity(
            event="queue_full",
            count=0,
            details=f"runway={metrics['runway_days']}d, current_ready={metrics['current_ready_rows']}"
        )
        write_daily_summary(metrics, [], [], [])
        return

    print(f"[Lead Engine] Run started. Mode: {'LIVE' if is_live else 'DRY RUN'}")
    import lead_engine
    lead_engine.run_lead_engine(live_override=is_live)


if __name__ == "__main__":
    main()
