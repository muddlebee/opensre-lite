#!/usr/bin/env bash
set -e

echo "============================================"
echo "  OpenSRE Lite Demo"
echo "============================================"
echo ""

# Generate some traffic to create realistic metrics
echo "Generating traffic against workload..."
for i in $(seq 1 100); do
  curl -s http://localhost:8080/ > /dev/null || true
done
echo "Done. Waiting for Prometheus to scrape..."
sleep 15
echo ""

# Run investigation with live Prometheus data
echo "Running investigation against live Prometheus..."
docker compose run --rm -e OPENSRE_LITE_STATIC=0 opensre-lite investigate \
  /alerts/latency_spike.json \
  --output /reports/demo_report.md \
  2>&1 | grep -E "(HTTP Request|Report written|matched template)"
echo ""

# Show report
echo "--- Report ---"
cat reports/demo_report.md
echo ""
echo "============================================"
echo "Demo complete!"
echo "============================================"
