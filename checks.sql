-- =====================================================================
-- checks.sql  -  Step 2: "SQL checks the data".
--
-- In plain English: this lines up what WE said we paid against what
-- the BANK says was paid, side by side, and writes down every place
-- they don't agree. Each check below looks for one kind of problem.
--
-- The result is a single list with these columns:
--   payment_ref | issue | detail | severity
-- Python reads this list in step 3.
-- =====================================================================


-- CHECK 1: We asked for a payment, but the bank has no record of it.
-- (Was it never sent? Is it stuck?)
SELECT i.payment_id                                         AS payment_ref,
       'MISSING_AT_BANK'                                    AS issue,
       'We instructed this payment but it is not on the bank statement.' AS detail,
       'HIGH'                                               AS severity
FROM internal_payments i
LEFT JOIN bank_statement b ON b.bank_reference = i.payment_id   -- Try to find the matching bank line...
WHERE b.bank_reference IS NULL                                  -- ...and keep only the ones with no match.

UNION ALL

-- CHECK 2: The bank paid something we have no instruction for.
-- (This is the most worrying one: money left that we didn't ask for.)
SELECT b.bank_reference,
       'UNEXPECTED_AT_BANK',
       'Bank paid ' || printf('£%.2f', b.amount_pence / 100.0)
         || ' to ' || b.payee_name || ' but we have no matching instruction.',
       'HIGH'
FROM bank_statement b
LEFT JOIN internal_payments i ON i.payment_id = b.bank_reference
WHERE i.payment_id IS NULL

UNION ALL

-- CHECK 3: Both sides have the payment, but the amounts differ.
SELECT i.payment_id,
       'AMOUNT_MISMATCH',
       'We expected ' || printf('£%.2f', i.amount_pence / 100.0)
         || ' but the bank paid ' || printf('£%.2f', b.amount_pence / 100.0)
         || ' (difference ' || printf('£%.2f', (b.amount_pence - i.amount_pence) / 100.0) || ').',
       'HIGH'
FROM internal_payments i
JOIN bank_statement b ON b.bank_reference = i.payment_id        -- Only payments found on both sides.
WHERE b.amount_pence <> i.amount_pence                          -- "<>" means "is not equal to".

UNION ALL

-- CHECK 4: The money went to a different bank account than we asked for.
SELECT i.payment_id,
       'ACCOUNT_MISMATCH',
       'Expected ' || i.sort_code || ' / ' || i.account_number
         || ' but bank paid ' || b.sort_code || ' / ' || b.account_number || '.',
       'HIGH'
FROM internal_payments i
JOIN bank_statement b ON b.bank_reference = i.payment_id
WHERE b.sort_code <> i.sort_code
   OR b.account_number <> i.account_number

UNION ALL

-- CHECK 5: The name on the bank side isn't spelled exactly the same.
-- SQL can only tell "same" or "not same". Python will look closer in
-- step 3 to decide whether it's a harmless difference ("Ltd" vs "Limited")
-- or a genuinely different person/company.
SELECT i.payment_id,
       'NAME_DIFFERS',
       i.beneficiary_name || ' || ' || b.payee_name,           -- Both names, separated by " || ", for Python.
       'REVIEW'
FROM internal_payments i
JOIN bank_statement b ON b.bank_reference = i.payment_id
WHERE upper(trim(b.payee_name)) <> upper(trim(i.beneficiary_name))   -- Ignore capitals and stray spaces.

UNION ALL

-- CHECK 6: Possible double payment: same account, same amount, same day,
-- but under two different payment IDs.
SELECT i2.payment_id,
       'POSSIBLE_DUPLICATE',
       'Same account, amount and date as ' || i1.payment_id || '.',
       'HIGH'
FROM internal_payments i1
JOIN internal_payments i2
  ON  i1.sort_code      = i2.sort_code
  AND i1.account_number = i2.account_number
  AND i1.amount_pence   = i2.amount_pence
  AND i1.payment_date   = i2.payment_date
  AND i1.payment_id     < i2.payment_id   -- Compare each pair once, and flag the later one.

ORDER BY payment_ref, issue;
