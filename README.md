## Project Overview
```text
A small Python + SQLite workflow that reconciles internal payment instructions against a bank statement, flags discrepancies, and records human decisions.
```

## How to run

```bash
python pipeline.py
```

## Project structure

```text
payment_project/
├── pipeline.py               # Main workflow: steps 1–3
├── record_decision.py        # Step 4: record a human decision
├── data/
│   ├── internal_payments.csv # What we instructed to pay
│   └── bank_statement.csv    # What the bank says it paid
├── sql/
│   ├── schema.sql            # Database tables
│   └── checks.sql            # Reconciliation checks
└── output/                   # Created automatically when you run the pipeline
```

## Recording a decision

```bash
python record_decision.py PAY-1002 HOLD "Priya Shah" "Bank paid £90 too much"
```
