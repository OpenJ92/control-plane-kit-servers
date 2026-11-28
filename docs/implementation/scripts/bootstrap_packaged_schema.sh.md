Source: [scripts/bootstrap_packaged_schema.sh](../../../scripts/bootstrap_packaged_schema.sh).
Maintain this companion when the bootstrap recipe or the packaged schema check changes.

The packaged-schema check compares installed Operations provenance to the selected commit and checks the exact SQL and bootstrap owner file hashes. For #456 the Operations selection advances to `b0dc5e29`. The SQL and the schema owner have the same contents as the previously qualified versions.
