"""
pipeline.py  -  Runs steps 1, 2 and 3 of the payment verification workflow.

    1. PYTHON gets the data     -> read the two files, check each row, load good rows into the database
    2. SQL checks the data      -> run checks.sql to find every disagreement
    3. PYTHON reviews & reports -> look closer at name differences, write the report,
                                   save the evidence, and alert the Payments team
    (4. A HUMAN decides         -> done separately with record_decision.py)

How to run it:
    python3 pipeline.py

Reports go into output/. The local database is payments.db.
"""

# ---------------------------------------------------------------------------
# Tools we borrow from Python's built-in toolbox (nothing extra to install).
# ---------------------------------------------------------------------------
import csv                      # reads and writes spreadsheet-style .csv files
import hashlib                  # makes a "fingerprint" of a file, to prove it wasn't changed later
import json                     # saves structured information in a readable text file
import re                       # finds patterns in text, e.g. "exactly 8 digits"
import sqlite3                  # a small database that lives in a single file
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation   # exact money maths (no rounding surprises)
from difflib import SequenceMatcher             # scores how similar two pieces of text are
from pathlib import Path


# ---------------------------------------------------------------------------
# Settings. Kept in one place so they're easy to find and change.
# ---------------------------------------------------------------------------
BASE = Path(__file__).parent
INTERNAL_FILE = BASE / "internal_payments.csv"   # what we asked to pay
BANK_FILE     = BASE / "bank_statement.csv"      # what the bank says it paid
DATABASE      = BASE / "payments.db"
SCHEMA_SQL    = BASE / "schema.sql"
CHECKS_SQL    = BASE / "checks.sql"
OUTPUT        = BASE / "output"

# How similar two names must be (0 = nothing alike, 1 = identical).
NAME_AUTO_CLEAR = 0.90   # at or above this: treat as the same company, no human needed
NAME_REVIEW     = 0.75   # between the two: a person should take a quick look
                         # below 0.75: treat as a different company (serious)


# ===========================================================================
# STEP 1  -  PYTHON GETS THE DATA
# ===========================================================================

def check_row(row: dict, id_field: str) -> list[str]:
    """
    Look at ONE payment row and return a list of everything wrong with it.
    An empty list means the row looks fine.
    """
    problems = []

    # Every important box must be filled in.
    if None in row:
        return ["Extra CSV columns"]
    if any(" || " in (v or "") for v in row.values()):
        return ["Reserved field separator in input"]
    if None in row.values():
        return ["Missing CSV fields"]
    for field, value in row.items():
        if value is None or value.strip() == "":
            problems.append(f"'{field}' is empty")

    # Sort code must look like 12-34-56.
    if not re.fullmatch(r"\d{2}-\d{2}-\d{2}", row.get("sort_code", "")):
        problems.append(f"sort code '{row.get('sort_code')}' is not in the form 12-34-56")

    # UK account numbers are exactly 8 digits.
    if not re.fullmatch(r"\d{8}", row.get("account_number", "")):
        problems.append(f"account number '{row.get('account_number')}' is not 8 digits")

    # Amount must be a real number, above zero, with no more than 2 decimal places.
    try:
        amount = Decimal(row.get("amount", ""))
        if not amount.is_finite() or amount > Decimal("92233720368547758.07"):
            return problems + ["Amount outside supported range"]
        if amount <= 0:
            problems.append(f"amount {amount} is not above zero")
        if amount != amount.quantize(Decimal("0.01")):
            problems.append(f"amount {amount} has more than 2 decimal places")
    except InvalidOperation:
        problems.append(f"amount '{row.get('amount')}' is not a number")

    # Only pounds are allowed in this example.
    if row.get("currency") != "GBP":
        problems.append(f"currency '{row.get('currency')}' is not GBP")

    # The date must be a real date written as YYYY-MM-DD.
    date_field = "payment_date" if "payment_date" in row else "value_date"
    try:
        datetime.strptime(row.get(date_field, ""), "%Y-%m-%d")
    except ValueError:
        problems.append(f"date '{row.get(date_field)}' is not a valid YYYY-MM-DD date")

    return problems


def to_pence(amount_text: str) -> int:
    """Turn '8340.50' into 834050. Whole pence avoid rounding errors."""
    return int(Decimal(amount_text) * 100)


def read_and_check(path: Path, id_field: str):
    """
    Read a whole CSV file. Split rows into 'good' (passed every check)
    and 'rejected' (failed at least one check, with the reasons).
    """
    good, rejected = [], []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {id_field, "sort_code", "account_number", "amount", "currency"}
        required.update(("payment_date", "beneficiary_name") if id_field == "payment_id"
                        else ("value_date", "payee_name"))
        if set(reader.fieldnames or []) != required or len(reader.fieldnames) != len(required):
            raise ValueError(f"Unexpected columns in {path.name}")
        seen = set()
        for row in reader:
            problems = check_row(row, id_field)
            if row[id_field] in seen:
                raise ValueError(f"Duplicate reference in {path.name}: {row[id_field]}")
            if problems:
                rejected.append({"source": path.name,
                                 "reference": row.get(id_field, "?"),
                                 "reasons": "; ".join(problems)})
            else:
                seen.add(row[id_field])
                good.append(row)
    return good, rejected


def load_into_database(conn, internal_rows, bank_rows):
    """
    Put the good rows into the database.

    'with conn:' means: do ALL of this, or NONE of it. If anything fails
    halfway, the database is left exactly as it was before.

    In this demo we clear the day's tables first so you can rerun it.
    (A real system would keep every day's batch and label it by date.)
    """
    conn.execute("DELETE FROM internal_payments")
    conn.execute("DELETE FROM bank_statement")

    # The '?' marks are placeholders. The database fills them in safely,
    # so a strange value in the file can never be run as a command.
    conn.executemany(
        """INSERT INTO internal_payments
           (payment_id, payment_date, beneficiary_name, sort_code,
            account_number, amount_pence, currency)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [(r["payment_id"], r["payment_date"], r["beneficiary_name"].strip(),
          r["sort_code"], r["account_number"], to_pence(r["amount"]), r["currency"])
         for r in internal_rows],
    )
    conn.executemany(
        """INSERT INTO bank_statement
           (bank_reference, value_date, payee_name, sort_code,
            account_number, amount_pence, currency)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [(r["bank_reference"], r["value_date"], r["payee_name"].strip(),
          r["sort_code"], r["account_number"], to_pence(r["amount"]), r["currency"])
         for r in bank_rows],
    )


# ===========================================================================
# STEP 2  -  SQL CHECKS THE DATA  (Python just asks SQL to run the checks)
# ===========================================================================

def run_sql_checks(conn) -> list[dict]:
    """Run every check in checks.sql and hand back the list of problems found."""
    sql = CHECKS_SQL.read_text(encoding="utf-8")
    cursor = conn.execute(sql)
    columns = [c[0] for c in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


# ===========================================================================
# STEP 3  -  PYTHON REVIEWS AND REPORTS THE RESULTS
# ===========================================================================

# Words that don't change WHO a company is, so we ignore them when comparing names.
FILLER_WORDS = {"LTD", "LIMITED", "PLC", "LLP", "CO", "COMPANY", "THE"}

def tidy_name(name: str) -> str:
    """
    Make two names comparable:
    'Mock & Sons Ltd'      -> 'MOCK AND SONS'
    'Mock and Sons Limited' -> 'MOCK AND SONS'
    """
    name = name.upper().replace("&", " AND ")
    name = re.sub(r"[^A-Z0-9 ]", " ", name)              # drop dots, commas, dashes...
    words = [w for w in name.split() if w not in FILLER_WORDS]
    return " ".join(words)


def name_similarity(a: str, b: str) -> float:
    """Score from 0 to 1 for how alike two names are after tidying."""
    a, b = tidy_name(a), tidy_name(b)
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def review_name_differences(sql_findings: list[dict]):
    """
    SQL could only say 'these names are not spelled identically'.
    Here Python looks closer and sorts each one into:
      - cleared  (same company, just written differently)
      - medium   (fairly close; a person should glance at it)
      - high     (looks like a different company)
    """
    kept, cleared = [], []
    for f in sql_findings:
        if f["issue"] != "NAME_DIFFERS":
            kept.append(f)                                # not a name issue: keep as is
            continue

        ours, banks = f["detail"].split(" || ")
        score = name_similarity(ours, banks)
        note = f"We expected '{ours}', bank paid '{banks}' (similarity {score:.0%})."

        if score >= NAME_AUTO_CLEAR:
            cleared.append({**f, "detail": note, "issue": "NAME_MATCH_CLEARED", "severity": "INFO"})
        elif score >= NAME_REVIEW:
            kept.append({**f, "detail": note, "issue": "NAME_SIMILAR", "severity": "MEDIUM"})
        else:
            kept.append({**f, "detail": note, "issue": "BENEFICIARY_NAME_MISMATCH", "severity": "HIGH"})
    return kept, cleared


def update_statuses(conn, exceptions: list[dict]):
    """
    Give each payment a status:
      VERIFIED      - on both sides and nothing wrong
      NEEDS_REVIEW  - at least one problem; waits for a human
    """
    flagged = {e["payment_ref"] for e in exceptions}
    conn.execute("UPDATE internal_payments SET status = 'VERIFIED'")
    conn.executemany(
        "UPDATE internal_payments SET status = 'NEEDS_REVIEW' WHERE payment_id = ?",
        [(ref,) for ref in flagged],
    )


def save_exceptions(conn, run_id: str, exceptions: list[dict], now: str):
    """Keep a permanent copy of every problem in the database."""
    conn.executemany(
        """INSERT INTO exceptions (run_id, payment_ref, issue, detail, severity, found_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [(run_id, e["payment_ref"], e["issue"], e["detail"], e["severity"], now)
         for e in exceptions],
    )


def file_fingerprint(path: Path) -> str:
    """A SHA-256 'fingerprint'. If even one character in the file changes, this changes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_reports(run_dir: Path, run_id, now, exceptions, cleared, rejected, conn):
    """Write the files a person (or an auditor) will look at."""
    run_dir.mkdir(parents=True, exist_ok=False)

    # 1. The exception report: one line per problem, most serious first.
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    exceptions = sorted(exceptions, key=lambda e: (order.get(e["severity"], 9), e["payment_ref"]))
    with open(run_dir / "exceptions_report.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["severity", "payment_ref", "issue", "detail"])
        writer.writeheader()
        for e in exceptions:
            writer.writerow({k: e[k] for k in writer.fieldnames})

    # 2. Rows thrown out at step 1, with the reasons.
    with open(run_dir / "rejected_records.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "reference", "reasons"])
        writer.writeheader()
        writer.writerows(rejected)

    # 3. The evidence file: what we checked, when, and fingerprints of the exact input files.
    statuses = dict(conn.execute(
        "SELECT status, COUNT(*) FROM internal_payments GROUP BY status").fetchall())
    evidence = {
        "run_id": run_id,
        "run_at_utc": now,
        "input_files": {
            INTERNAL_FILE.name: file_fingerprint(INTERNAL_FILE),
            BANK_FILE.name: file_fingerprint(BANK_FILE),
        },
        "settings": {"name_auto_clear": NAME_AUTO_CLEAR, "name_review": NAME_REVIEW},
        "payment_statuses": statuses,
        "rows_rejected_at_intake": len(rejected),
        "exceptions_by_severity": {
            s: sum(1 for e in exceptions if e["severity"] == s) for s in ("HIGH", "MEDIUM", "LOW")
        },
        "name_differences_auto_cleared": cleared,
    }
    (run_dir / "evidence.json").write_text(json.dumps(evidence, indent=2))
    return exceptions, statuses


def alert_payments_team(run_id, exceptions, rejected, statuses, run_dir):
    """
    Tell the Payments team what needs attention.
    Here we just print the message and save it. In real life this would be
    sent by email, Slack or Teams.
    """
    high = [e for e in exceptions if e["severity"] == "HIGH"]
    lines = [
        f"Payment verification run {run_id}",
        f"Verified: {statuses.get('VERIFIED', 0)}   "
        f"Needs review: {statuses.get('NEEDS_REVIEW', 0)}   "
        f"Rejected at intake: {len(rejected)}",
        f"High-severity issues: {len(high)}",
        "",
    ]
    lines += [f"  [{e['severity']}] {e['payment_ref']}  {e['issue']}: {e['detail']}" for e in exceptions]
    if rejected:
        lines += ["", "Rejected before checking (fix the source data):"]
        lines += [f"  {r['reference']} ({r['source']}): {r['reasons']}" for r in rejected]
    lines += ["", f"Full report: {run_dir / 'exceptions_report.csv'}",
              "Record decisions with: python3 record_decision.py <payment_ref> APPROVE|HOLD|ESCALATE \"<your name>\" \"<reason>\""]

    message = "\n".join(lines)
    (run_dir / "alert.txt").write_text(message, encoding="utf-8")
    print(message)


# ===========================================================================
# PUT IT ALL TOGETHER
# ===========================================================================

def main():
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_id = datetime.now(timezone.utc).strftime("RUN-%Y%m%d-%H%M%S-%f")
    run_dir = OUTPUT / run_id

    conn = sqlite3.connect(DATABASE)
    conn.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
    if "run_id" not in {r[1] for r in conn.execute("PRAGMA table_info(decisions)")}:
        conn.execute("ALTER TABLE decisions ADD COLUMN run_id TEXT NOT NULL DEFAULT 'legacy'")

    # STEP 1
    internal_ok, internal_bad = read_and_check(INTERNAL_FILE, "payment_id")
    bank_ok, bank_bad = read_and_check(BANK_FILE, "bank_reference")
    rejected = internal_bad + bank_bad
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        load_into_database(conn, internal_ok, bank_ok)

        # STEP 2
        findings = run_sql_checks(conn)
        conn.execute("DELETE FROM current_run")
        conn.execute("INSERT INTO current_run VALUES (?)", (run_id,))

        # STEP 3
        exceptions, cleared = review_name_differences(findings)
        update_statuses(conn, exceptions)
        save_exceptions(conn, run_id, exceptions + cleared, now)
    exceptions, statuses = write_reports(run_dir, run_id, now, exceptions, cleared, rejected, conn)
    alert_payments_team(run_id, exceptions, rejected, statuses, run_dir)

    conn.close()


if __name__ == "__main__":
    main()
