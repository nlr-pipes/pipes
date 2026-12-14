-- Catalog item status rename (docs/superpowers/specs/2026-12-14-catalog-item-status-rename-design.md)
--
--   curation_required -> uncurated
--   version_curated   -> published
--   in_curation       -> unchanged
--
-- Run ONCE per database (local, then AWS) right after deploying the new code.
-- Safe to run again: a second run matches no rows. Everything runs in one transaction;
-- check the "after" output and the empty "unexpected" result before the COMMIT is reached
-- (or replace COMMIT with ROLLBACK for a dry run).
--
-- Example:  psql "$DATABASE_URL" -f scripts/sql/catalog_item_status_rename.sql

BEGIN;

-- before
SELECT status, count(*) FROM pipes_catalog_items GROUP BY status ORDER BY status;

UPDATE pipes_catalog_items SET status = 'uncurated' WHERE status = 'curation_required';
UPDATE pipes_catalog_items SET status = 'published' WHERE status = 'version_curated';

-- after
SELECT status, count(*) FROM pipes_catalog_items GROUP BY status ORDER BY status;

-- unexpected: must return no rows
SELECT id, status FROM pipes_catalog_items
WHERE status NOT IN ('uncurated', 'in_curation', 'published');

COMMIT;

-- Rollback (only if the new code is also rolled back):
--   BEGIN;
--   UPDATE pipes_catalog_items SET status = 'curation_required' WHERE status = 'uncurated';
--   UPDATE pipes_catalog_items SET status = 'version_curated' WHERE status = 'published';
--   COMMIT;
