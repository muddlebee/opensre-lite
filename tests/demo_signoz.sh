#!/usr/bin/env bash
set -e

echo "============================================"
echo "  OpenSRE + SigNoz Integration Demo"
echo "============================================"
echo ""

# Show classification
echo "Step 1: Classify the SigNoz alert"
echo "-----------------------------------"
OPENSRE_LITE_STATIC=1 opensre-lite classify tests/alerts/signoz_latency.json
echo ""

# Show template listing
echo "Step 2: List available templates"
echo "-----------------------------------"
OPENSRE_LITE_STATIC=1 opensre-lite list-templates | grep -E "(latency_spike|signoz)"
echo ""

# Run investigation
echo "Step 3: Execute investigation template"
echo "-----------------------------------"
OPENSRE_LITE_STATIC=1 opensre-lite investigate tests/alerts/signoz_latency.json 2>/dev/null
echo ""

echo "============================================"
echo "  Demo Complete"
echo "============================================"
echo ""
echo "What happened:"
echo "  1. Alert 'PaymentServiceHighLatency' received from SigNoz"
echo "  2. Classifier matched 'latency_spike_signoz' template (source=signoz)"
echo "  3. Template executed 6 steps across 3 parallel layers:"
echo "     Layer 1: latency_p99, error_rate, request_rate (parallel)"
echo "     Layer 2: slow_traces, error_logs (conditional, parallel)"
echo "     Layer 3: db_connections (depends on Layer 2)"
echo "  4. Evidence collected from SigNoz metrics, traces, and logs"
echo "  5. Report generated in < 0.1s"
echo ""
echo "To run against a LIVE SigNoz instance:"
echo "  export SIGNOZ_URL=https://your-instance.signoz.cloud"
echo "  export SIGNOZ_API_KEY=your-api-key"
echo "  opensre-lite investigate tests/alerts/signoz_latency.json"
echo ""
