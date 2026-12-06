-- Multiplies the archived items of a DSpace 10 database: every item, with its
-- bundles, bitstreams, metadata, policies, handle, collections and relationships,
-- is copied :copies - 1 times. Copy k of object u gets uuid md5(u || ':' || k),
-- so foreign keys are remapped with the same function and no mapping table.
-- Relationships are copied within a copy (copy k of a publication points to
-- copy k of its authors), titles of copies get " · #k". Bitstream copies share
-- the stored file (internal_id). Run on a THROWAWAY copy, never on production:
--   psql -v copies=100 -f scale.sql
\set ON_ERROR_STOP 1
BEGIN;
CREATE TEMP TABLE src_item AS
SELECT uuid FROM item WHERE in_archive AND NOT withdrawn;
CREATE TEMP TABLE src_bundle AS
SELECT bundle_id AS uuid FROM item2bundle WHERE item_id IN (SELECT uuid FROM src_item);
CREATE TEMP TABLE src_bitstream AS
SELECT bitstream_id AS uuid FROM bundle2bitstream
 WHERE bundle_id IN (SELECT uuid FROM src_bundle);
CREATE TEMP TABLE src_all AS
SELECT uuid FROM src_item UNION SELECT uuid FROM src_bundle
UNION SELECT uuid FROM src_bitstream;
ALTER TABLE src_all ADD PRIMARY KEY (uuid);
CREATE TEMP TABLE k AS SELECT generate_series(1, :copies - 1) AS k;

CREATE FUNCTION pg_temp.m(u uuid, k int) RETURNS uuid
LANGUAGE sql IMMUTABLE AS $$ SELECT md5(u::text || ':' || k)::uuid $$;
-- remap only objects that are being copied (not collections, people, groups)
CREATE FUNCTION pg_temp.r(u uuid, k int) RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM src_all WHERE uuid = u)
              THEN pg_temp.m(u, k) ELSE u END $$;

INSERT INTO dspaceobject (uuid) SELECT pg_temp.m(uuid, k) FROM src_all, k;

INSERT INTO item (uuid, in_archive, withdrawn, discoverable, last_modified,
                  submitter_id, owning_collection)
SELECT pg_temp.m(i.uuid, k), in_archive, withdrawn, discoverable,
       last_modified - make_interval(mins => k), submitter_id, owning_collection
  FROM item i JOIN src_item s USING (uuid), k;

INSERT INTO bitstream (uuid, bitstream_format_id, checksum, checksum_algorithm,
                       internal_id, deleted, store_number, sequence_id, size_bytes)
SELECT pg_temp.m(b.uuid, k), bitstream_format_id, checksum, checksum_algorithm,
       internal_id, deleted, store_number, sequence_id, size_bytes
  FROM bitstream b JOIN src_bitstream s USING (uuid), k;

INSERT INTO bundle (uuid, primary_bitstream_id)
SELECT pg_temp.m(b.uuid, k), pg_temp.r(primary_bitstream_id, k)
  FROM bundle b JOIN src_bundle s USING (uuid), k;

INSERT INTO item2bundle (item_id, bundle_id)
SELECT pg_temp.m(item_id, k), pg_temp.m(bundle_id, k)
  FROM item2bundle JOIN src_bundle s ON s.uuid = bundle_id, k;

INSERT INTO bundle2bitstream (bundle_id, bitstream_id, bitstream_order)
SELECT pg_temp.m(bundle_id, k), pg_temp.m(bitstream_id, k), bitstream_order
  FROM bundle2bitstream JOIN src_bitstream s ON s.uuid = bitstream_id, k;

INSERT INTO collection2item (collection_id, item_id)
SELECT collection_id, pg_temp.m(item_id, k)
  FROM collection2item JOIN src_item s ON s.uuid = item_id, k;

INSERT INTO metadatavalue (metadata_field_id, text_value, text_lang, place,
                           authority, confidence, dspace_object_id, security_level)
SELECT v.metadata_field_id,
       CASE WHEN f.element = 'title' AND f.qualifier IS NULL
                 AND v.dspace_object_id IN (SELECT uuid FROM src_item)
            THEN v.text_value || ' · #' || k ELSE v.text_value END,
       v.text_lang, v.place, v.authority, v.confidence,
       pg_temp.m(v.dspace_object_id, k), v.security_level
  FROM metadatavalue v
  JOIN src_all s ON s.uuid = v.dspace_object_id
  JOIN metadatafieldregistry f USING (metadata_field_id)
  JOIN metadataschemaregistry sc USING (metadata_schema_id), k
 WHERE NOT (sc.short_id = 'dc' AND f.element = 'identifier' AND f.qualifier = 'uri');

INSERT INTO resourcepolicy (policy_id, resource_type_id, action_id, start_date,
                            end_date, rpname, rptype, rpdescription, eperson_id,
                            epersongroup_id, dspace_object)
SELECT nextval('resourcepolicy_seq'), resource_type_id, action_id, start_date,
       end_date, rpname, rptype, rpdescription, eperson_id, epersongroup_id,
       pg_temp.m(dspace_object, k)
  FROM resourcepolicy JOIN src_all s ON s.uuid = dspace_object, k;

-- handles: prefix/<suffix + 100000 k>, plus the matching dc.identifier.uri
CREATE TEMP TABLE new_handle AS
SELECT pg_temp.m(h.resource_id, k) AS resource_id, h.resource_type_id,
       split_part(h.handle, '/', 1) || '/'
         || (split_part(h.handle, '/', 2)::bigint + 100000 * k) AS handle
  FROM handle h JOIN src_item s ON s.uuid = h.resource_id, k
 WHERE split_part(h.handle, '/', 2) ~ '^[0-9]+$';
INSERT INTO handle (handle_id, handle, resource_type_id, resource_id)
SELECT nextval('handle_id_seq'), handle, resource_type_id, resource_id FROM new_handle;
INSERT INTO metadatavalue (metadata_field_id, text_value, place, confidence,
                           dspace_object_id)
SELECT f.metadata_field_id,
       regexp_replace(v.text_value, '[^/]+/[^/]+$', '') || n.handle, 0, -1,
       n.resource_id
  FROM new_handle n
  JOIN metadatavalue v
    ON v.dspace_object_id = (SELECT h.resource_id FROM handle h
                              WHERE h.handle = split_part(n.handle, '/', 1) || '/'
                                    || (split_part(n.handle, '/', 2)::bigint % 100000))
  JOIN metadatafieldregistry f ON f.metadata_field_id = v.metadata_field_id
  JOIN metadataschemaregistry sc USING (metadata_schema_id)
 WHERE sc.short_id = 'dc' AND f.element = 'identifier' AND f.qualifier = 'uri';

INSERT INTO relationship (id, left_id, type_id, right_id, place, left_place,
                          right_place, leftward_value, rightward_value,
                          latest_version_status)
SELECT nextval('relationship_id_seq'), pg_temp.m(left_id, k), type_id,
       pg_temp.m(right_id, k), place, left_place, right_place, leftward_value,
       rightward_value, latest_version_status
  FROM relationship, k
 WHERE left_id IN (SELECT uuid FROM src_item) AND right_id IN (SELECT uuid FROM src_item);
COMMIT;
VACUUM ANALYZE;
