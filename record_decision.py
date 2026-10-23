"""
record_decision.py  -  Step 4: a HUMAN makes the decision, and it is recorded.

In plain English: after someone in the Payments team has looked into a
flagged payment, they use this to write down what they decided and why.
The decision is saved permanently and can't be edited or deleted
(the database itself refuses), so there is always an honest audit trail.

How to use it:
    python record_decision.py PAY-1002 HOLD "Priya Shah" "Bank paid £90 too much; recall requested"
    python record_decision.py --history            (show every decision made so far)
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
        "SELECT decided_at, payment_ref, decision, decided_by, reason "
        "FROM decisions ORDER BY decision_id").fetchall()
    if not rows:
        print("No decisions recorded yet.")
    for r in rows:
        print(" | ".join(r))


def record(conn, payment_ref, decision, decided_by, reason):
    decision = decision.upper()

    # Only allow a decision on a payment that the checks actually flagged.
    flagged = conn.execute(
        "SELECT 1 FROM exceptions WHERE payment_ref = ? AND severity <> 'INFO' LIMIT 1",
        (payment_ref,)).fetchone()
    if not flagged:
        sys.exit(f"{payment_ref} has no open exceptions, so there is nothing to decide.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Save the decision AND update the payment's status together:
    # both happen, or neither does.
    with conn:
        conn.execute(
            "INSERT INTO decisions (payment_ref, decision, decided_by, reason, decided_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (payment_ref, decision, decided_by, reason, now))
        conn.execute(
            "UPDATE internal_payments SET status = ? WHERE payment_id = ?",
            (NEW_STATUS[decision], payment_ref))

    print(f"Recorded: {payment_ref} -> {decision} by {decided_by} at {now}")


def main():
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
        print(__doc__)
    conn.close()


if __name__ == "__main__":
    main()
