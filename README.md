# Automated Payment Checker

A Python and SQLite demo that reconciles payment instructions against a bank statement. It flags discrepancies, prioritises them for review and records a reviewer’s decision for each flagged reference.

**All example records are synthetic.** The CSVs use invented names, a placeholder sort code and numbered dummy accounts. The program runs locally, makes no bank connections and never moves funds. Keep real financial data out of this demo.

## Quick start

Use Python 3.10 or newer with the standard SQLite module. No packages, credentials or database setup are required. On Windows, replace `python3` with `py -3`.

```sh
git clone https://github.com/SamLyu611/Automated-Payment-Checker.git
cd Automated-Payment-Checker
python3 pipeline.py
```

The example has 11 instructions and 9 bank entries. The first run should produce this summary.

```text
Verified: 3   Needs review: 6   Rejected at intake: 2
High-severity issues: 6
```

Six instructions need review. One additional bank entry has no matching instruction, bringing the exception report to seven rows. Six are high severity and one is medium.

## Investigate a discrepancy

For `DEMO-002`, the instruction specifies £125.50 and the statement shows £135.50. Record a hold while investigating the £10 difference, then inspect the history.

```sh
python3 record_decision.py DEMO-002 HOLD "Demo reviewer" "Check the £10 difference"
python3 record_decision.py --history
python3 -m unittest -v
```

The reviewer can choose `APPROVE`, `HOLD` or `ESCALATE`. Each decision needs a name and reason. To revise a decision, append another entry. SQLite triggers block updates and deletes on the decision table. The tests use temporary copies of the fixtures.

## How it works

1. [Python](pipeline.py) validates dates, GBP amounts and account formats before loading the two CSVs. It stores money in integer pence.
2. [Six SQL checks](checks.sql) use left joins in both directions to find unmatched records, inner joins to compare amounts, account details and names, and a self-join to flag possible duplicates. A duplicate candidate shares a date, account and amount with another instruction under a different reference.
3. Python normalises names and scores spelling differences. A score of 90% or above clears the name difference alone. Scores from 75% to below 90% prompt review. Lower scores raise a high-severity exception.
4. [Decision recording](record_decision.py) accepts references flagged in the latest run. A rerun refreshes the payment statuses and preserves prior exceptions and decisions by run ID.

## Outputs

The scripts resolve paths relative to their own location. Keep the Python, SQL and CSV files together in the repository root. Each run writes a separate directory under `output/`.

| File | Contents |
| --- | --- |
| `exceptions_report.csv` | Discrepancies ordered by severity |
| `rejected_records.csv` | Invalid input references and reasons |
| `evidence.json` | Input hashes, thresholds, counts and cleared name differences |
| `alert.txt` | Human-readable summary for the reviewer |

The local [SQLite database](schema.sql) is created as `payments.db` in the project root. Git ignores the database and generated reports.

## Scope

This single-user exercise assumes unique references within each input and one bank entry per settled instruction. Split payments, settlement delays and reversals need separate handling. Name similarity is a heuristic and cannot verify account ownership. The local history is useful for tracing decisions but anyone with file access can replace the database.
