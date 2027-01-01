"""
record_decision.py  -  Step 4: a HUMAN makes the decision, and it is recorded.

In plain English: after someone in the Payments team has looked into a
flagged payment, they use this to write down what they decided and why.
The decision is saved permanently and can't be edited or deleted
(the database itself refuses), so there is always an honest audit trail.

How to use it:
    python3 record_decision.py DEMO-002 HOLD "Demo reviewer" "Check the £10 difference"
    python3 record_decision.py --history            (show every decision made so far)
"""

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DATABASE = Path(__file__).parent / "payments.db"

# What each decision changes the payment's status to.
NEW_STATUS = {"APPROVE": "APPROVED", "HOLD": "HELD", "ESCALATE": "ESCALATED"}


def show_history(conn):
    """Print every decision, oldest first."""
    rows = conn.execute(
        "SELECT decided_at, run_id, payment_ref, decision, decided_by, reason "
        "FROM decisions ORDER BY decision_id").fetchall()
    if not rows:
        print("No decisions recorded yet.")
    for r in rows:
        print(" | ".join(r))


def record(conn, payment_ref, decision, decided_by, reason):
    decision = decision.upper()

    # Only allow a decision on a payment that the checks actually flagged.
    flagged = conn.execute(
        "SELECT run_id FROM exceptions JOIN current_run USING (run_id) WHERE payment_ref = ? AND severity <> 'INFO' LIMIT 1",
        (payment_ref,)).fetchone()
    if not flagged:
        sys.exit(f"{payment_ref} has no open exceptions, so there is nothing to decide.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Save the decision AND update the payment's status together:
    # both happen, or neither does.
    with conn:
        conn.execute(
            "INSERT INTO decisions (run_id, payment_ref, decision, decided_by, reason, decided_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (flagged[0], payment_ref, decision, decided_by.strip(), reason.strip(), now))
        conn.execute(
            "UPDATE internal_payments SET status = ? WHERE payment_id = ?",
            (NEW_STATUS[decision], payment_ref))

    print(f"Recorded: {payment_ref} -> {decision} by {decided_by} at {now}")


def main():
    if not DATABASE.is_file():
        sys.exit("Run python3 pipeline.py first.")
    conn = sqlite3.connect(DATABASE)
    args = sys.argv[1:]

    if args == ["--history"]:
        show_history(conn)
    elif len(args) == 4 and args[1].upper() in NEW_STATUS:
        try:
            record(conn, *args)
        except sqlite3.IntegrityError as err:      # e.g. an empty reason
            sys.exit(f"Not saved: {err}")
    else:
        sys.exit(__doc__)
    conn.close()


if __name__ == "__main__":
    main()
