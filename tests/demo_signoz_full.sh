#!/usr/bin/env bash
set -e

echo "============================================"
echo "  OpenSRE + SigNoz Full-Stack Demo"
echo "============================================"
echo ""

# 1. CLI investigation
echo "Step 1: CLI Investigation"
echo "-----------------------------------"
OPENSRE_LITE_STATIC=1 opensre-lite classify tests/alerts/signoz_latency.json
echo ""
OPENSRE_LITE_STATIC=1 opensre-lite investigate tests/alerts/signoz_latency.json 2>/dev/null
echo ""

# 2. Webhook auto-investigation
echo "Step 2: Webhook Auto-Investigation"
echo "-----------------------------------"
python3 -c "
import asyncio, json
from opensre_lite.webhook import app
from httpx import AsyncClient, ASGITransport

async def test():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        payload = {
            'title': '[SigNoz] Payment Service High Latency',
            'commonLabels': {
                'alertname': 'PaymentServiceHighLatency',
                'severity': 'critical',
                'service_name': 'payment-service'
            },
            'commonAnnotations': {
                'summary': 'p99 latency > 500ms for payment-service'
            }
        }
        r = await client.post('/webhooks/generic', json=payload)
        data = r.json()
        print(f'Status: {data[\"status\"]}')
        print(f'Template: {data[\"template\"]}')
        print(f'Confidence: {data[\"confidence\"]}')
        print(f'Duration: {data[\"duration_sec\"]}s')
        hist = data.get('historical_context', {})
        if hist.get('similar_incidents_30d'):
            print(f'Similar incidents (30d): {hist[\"similar_incidents_30d\"]}')
        else:
            print('Historical context: no prior incidents yet')

asyncio.run(test())
" 2>/dev/null
echo ""

# 3. Knowledge base query
echo "Step 3: Knowledge Base Query"
echo "-----------------------------------"
python3 -c "
import asyncio
from opensre_lite.webhook import app
from httpx import AsyncClient, ASGITransport

async def test():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r = await client.get('/incidents')
        data = r.json()
        print(f'Total incidents stored: {data[\"count\"]}')
        for inc in data['incidents'][:3]:
            print(f'  - {inc[\"alert_name\"]} | {inc[\"template\"]} | {inc[\"confidence\"]} | {inc[\"created_at\"]}')

asyncio.run(test())
" 2>/dev/null
echo ""

echo "============================================"
echo "  Demo Complete"
echo "============================================"
echo ""
echo "To run the FULL stack with live SigNoz:"
echo "  docker compose -f tests/docker-compose.signoz.yml up -d"
echo ""
echo "Then send a real SigNoz alert webhook:"
echo "  curl -X POST http://localhost:8000/webhooks/signoz \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d @tests/alerts/signoz_latency.json"
echo ""
echo "View stored incidents:"
echo "  curl http://localhost:8000/incidents"
echo ""
