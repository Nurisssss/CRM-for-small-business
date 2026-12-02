-- Merge two profiles of the same customer (customer changed the phone number).
-- Set the ids in STEP 0 and run the whole file. On error: ROLLBACK;

-- STEP 0: who is merged into whom
DROP TABLE IF EXISTS temp.merge_args;
CREATE TEMP TABLE merge_args AS
SELECT 5 AS source_id,      -- duplicate (new phone), will be deleted
       4 AS target_id,      -- profile that stays
       2 AS manager_id;

BEGIN;

-- STEP 1: check the input
CREATE TEMP TABLE merge_guard (merge_input_is_valid INTEGER CHECK (merge_input_is_valid = 1));
INSERT INTO merge_guard
SELECT a.source_id <> a.target_id
   AND EXISTS (SELECT 1 FROM Customer WHERE customer_id = a.source_id)
   AND EXISTS (SELECT 1 FROM Customer WHERE customer_id = a.target_id)
   AND EXISTS (SELECT 1 FROM Employee WHERE employee_id = a.manager_id AND role = 'Manager')
FROM merge_args a;

CREATE TEMP TABLE merge_source AS SELECT c.* FROM Customer c JOIN merge_args a ON c.customer_id = a.source_id;
CREATE TEMP TABLE merge_target AS SELECT c.* FROM Customer c JOIN merge_args a ON c.customer_id = a.target_id;

-- STEP 2: move purchases, notes and points history
UPDATE Purchase      SET customer_id = (SELECT target_id FROM merge_args) WHERE customer_id = (SELECT source_id FROM merge_args);
UPDATE Customer_Note SET customer_id = (SELECT target_id FROM merge_args) WHERE customer_id = (SELECT source_id FROM merge_args);
UPDATE Points_Log    SET customer_id = (SELECT target_id FROM merge_args) WHERE customer_id = (SELECT source_id FROM merge_args);

-- STEP 3: add the points
UPDATE Customer
SET loyalty_points = loyalty_points + (SELECT loyalty_points FROM merge_source),
    email          = COALESCE(email, (SELECT email FROM merge_source)),
    last_updated   = date('now', 'localtime')
WHERE customer_id = (SELECT target_id FROM merge_args);

-- STEP 4: delete the duplicate, then keep the phone of the profile updated later (phone is UNIQUE)
DELETE FROM Customer WHERE customer_id = (SELECT source_id FROM merge_args);
UPDATE Customer SET phone = (SELECT CASE WHEN COALESCE(s.last_updated, '') >= COALESCE(t.last_updated, '') THEN s.phone ELSE t.phone END
                             FROM merge_source s, merge_target t),
       password_hash = COALESCE((SELECT password_hash FROM merge_source), password_hash)
WHERE customer_id = (SELECT target_id FROM merge_args);

-- STEP 5: note about the merge
INSERT INTO Customer_Note (customer_id, employee_id, note_text)
SELECT a.target_id, a.manager_id,
       'Merged duplicate profile #' || s.customer_id || ' into this one. '
       || CASE WHEN c.phone = t.phone THEN 'Phone not changed' ELSE 'Phone changed from ' || t.phone || ' to ' || c.phone END
       || '. Points added: ' || s.loyalty_points || '.'
FROM merge_args a, merge_source s, merge_target t JOIN Customer c ON c.customer_id = t.customer_id;

COMMIT;

DROP TABLE temp.merge_guard; DROP TABLE temp.merge_source; DROP TABLE temp.merge_target;

-- result
SELECT * FROM Customer WHERE customer_id = (SELECT target_id FROM merge_args);
SELECT purchase_id, customer_id, purchase_date, total_amount, payment_status FROM Purchase
WHERE customer_id = (SELECT target_id FROM merge_args) ORDER BY purchase_date;
SELECT * FROM Customer_Note WHERE customer_id = (SELECT target_id FROM merge_args);
-- must be 0
SELECT 'Purchase' AS left_over, COUNT(*) FROM Purchase WHERE customer_id = (SELECT source_id FROM merge_args)
UNION ALL SELECT 'Customer_Note', COUNT(*) FROM Customer_Note WHERE customer_id = (SELECT source_id FROM merge_args)
UNION ALL SELECT 'Points_Log', COUNT(*) FROM Points_Log WHERE customer_id = (SELECT source_id FROM merge_args);

-- SELECT customer_id, full_name, phone, email, loyalty_points, last_updated FROM Customer WHERE full_name LIKE '%Madina%';
