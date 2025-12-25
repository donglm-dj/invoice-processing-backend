#!/bin/bash
set -e

echo "=========================================="
echo "🚀 MS1 Email Ingestor - Starting..."
echo "=========================================="

# Function to wait for service
wait_for_service() {
    local host=$1
    local port=$2
    local service=$3
    local max_attempts=30
    local attempt=0

    echo "⏳ Waiting for $service at $host:$port..."
    
    while ! nc -z "$host" "$port" 2>/dev/null; do
        attempt=$((attempt + 1))
        if [ $attempt -ge $max_attempts ]; then
            echo "❌ ERROR: $service is not available after $max_attempts attempts"
            exit 1
        fi
        echo "   Attempt $attempt/$max_attempts - $service not ready, waiting..."
        sleep 2
    done
    
    echo "✅ $service is ready!"
}

# Wait for Redis
wait_for_service "${REDIS_HOST:-redis}" "${REDIS_PORT:-6379}" "Redis"

# Wait for RabbitMQ  
wait_for_service "${RABBITMQ_HOST:-rabbitmq}" "${RABBITMQ_PORT:-5672}" "RabbitMQ"

# Additional wait for RabbitMQ to be fully ready
echo "⏳ Waiting for RabbitMQ management API..."
sleep 5

# Configure Ngrok if auth token provided
if [ -n "$NGROK_AUTH_TOKEN" ]; then
    echo "🔧 Configuring Ngrok with auth token..."
    ngrok config add-authtoken "$NGROK_AUTH_TOKEN"
    echo "✅ Ngrok configured"
else
    echo "⚠️  WARNING: NGROK_AUTH_TOKEN not set. Webhook may not work properly."
fi

# Start Ngrok tunnel in background
echo "🌐 Starting Ngrok tunnel on port ${WEBHOOK_PORT:-8100}..."
ngrok http ${WEBHOOK_PORT:-8100} --log=stdout > /tmp/ngrok.log 2>&1 &
NGROK_PID=$!
echo "   Ngrok PID: $NGROK_PID"

# Wait for Ngrok to be ready
echo "⏳ Waiting for Ngrok API..."
for i in {1..15}; do
    if curl -s http://localhost:4040/api/tunnels > /dev/null 2>&1; then
        break
    fi
    echo "   Attempt $i/15..."
    sleep 2
done

# Get public URL from Ngrok
NGROK_URL=$(curl -s http://localhost:4040/api/tunnels | grep -o '"public_url":"https://[^"]*' | grep -o 'https://[^"]*' | head -1)

if [ -n "$NGROK_URL" ]; then
    echo "✅ Ngrok Public URL: $NGROK_URL"
    export NGROK_PUBLIC_URL="$NGROK_URL"
    echo "$NGROK_URL" > /tmp/ngrok_url.txt
else
    echo "⚠️  WARNING: Could not get Ngrok public URL"
fi

echo ""
echo "=========================================="
echo "✅ Infrastructure Ready"
echo "=========================================="
echo "Redis:     ${REDIS_HOST:-redis}:${REDIS_PORT:-6379}"
echo "RabbitMQ:  ${RABBITMQ_HOST:-rabbitmq}:${RABBITMQ_PORT:-5672}"
echo "Ngrok:     ${NGROK_URL:-Not available}"
echo "=========================================="
echo ""
echo "🎬 Starting application services..."
echo ""

# Execute the CMD (supervisord)
exec "$@"