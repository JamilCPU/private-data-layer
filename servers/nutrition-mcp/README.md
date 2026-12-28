# Nutrition MCP

Local implementation, pending deployment. Run uv run pytest here. Serve with
uv run uvicorn server:app --factory --host 0.0.0.0 --port 8000 inside the private network.
Keep the endpoints internal and restrict ingress to the OAuth gateway.

Run two processes with distinct GATEWAY_SECRET values for the x-gateway-secret
header. Both use READER_DSN with the nutrition_reader role. Configure the gateway
with the corresponding secret_header and secret_env for each /mcp backend.

* MODE=reader, backend nutrition, scope nutrition:read.
* MODE=writer, backend nutritionlog, scope nutrition:write. Only this process gets
  INGEST_URL (full HTTPS /v1/ingest URL), INGEST_DEVICE and INGEST_TOKEN scoped to
  nutrition. Trust the internal CA using SSL_CERT_FILE. Grant both scopes only
  to approved logging clients. No delete tool is exposed.

Provision the nutrition schema and roles in the store, apply config/nutrition.sql
as nutrition_owner, then enable the nutrition mapping from sources.example.yaml
and check grants. Test against a disposable database before production.

## Agent behavior

Ask for a local date and time zone if ambiguous. Read day_log before estimating
remaining macros. Use kcal, protein_g, carb_g, fat_g and fiber_g consistently.
Never treat missing nutrient values as zero. Estimates keep their source.
Save cooking or shopping plans only when requested. Mark eaten only on confirmation.
Reuse the entry key for corrections, submitting all remaining items with the next
revision. Use the same key and revision on network retries. Resolve timeouts by
reading back first. Separate keys for the same meal can still double count.

Save a cooked batch with the original ingredient quantities, their total nutrients
and the measured final yield in grams. Use preview_portion before serving.
A meal references the batch by key and grams. The server allocates ingredients
proportionally, assuming an even mix. Plans do not reserve portions.

## Before rollout

Exercise concurrent writes and timeout recovery against PostgreSQL and the real
ingest service. The advisory lock serializes cooperating callers during normal
requests but does not cover delayed commits after a network timeout. Reads load
the latest version of every entry. Add indexed projections for larger histories.
Verify recovery from backup, gateway authorization, and tunnel access separately.
