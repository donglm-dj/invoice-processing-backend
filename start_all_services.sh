#!/bin/bash
set -e

echo "======================================="
echo " STARTING ALL SERVICES (manual)"
echo "======================================="

# -----------------------------
# 1. Start Redis Docker
# -----------------------------
CONTAINER_NAME="redis-container"
echo "[1] Checking Redis..."
if [ "$(docker ps -q -f name=$CONTAINER_NAME)" ]; then
    echo "✔ Redis is already running."
elif [ "$(docker ps -aq -f name=$CONTAINER_NAME)" ]; then
    echo "ℹ Redis container exists → starting..."
    docker start $CONTAINER_NAME
else
    echo "ℹ Redis not found → creating..."
    docker run -d --name $CONTAINER_NAME -p 6379:6379 redis:latest
fi
echo "---------------------------------------"

# -----------------------------
# Function to start a service
# -----------------------------
start_service() {
    local SERVICE_NAME="$1"
    local SERVICE_DIR="$2"
    
    echo "[$SERVICE_NAME] Starting..."
    cd "$SERVICE_DIR"
    
    # Activate virtual environment
    if [ -f ".venv/bin/activate" ]; then
        source .venv/bin/activate
    else
        echo "⚠ .venv not found in $SERVICE_DIR, skipping..."
        cd - >/dev/null
        return
    fi
    
    # Load .env safely (line by line, handles all special chars)
    if [ -f ".env" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            # Skip comments and empty lines
            [[ "$line" =~ ^[[:space:]]*# ]] && continue
            [[ -z "$line" ]] && continue
            
            # Export the line as-is
            if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*=.* ]]; then
                export "$line"
            fi
        done < .env
    fi
    
    # Run main.py in background
    nohup python app/main.py >> "${SERVICE_NAME}.log" 2>&1 &
    echo "✔ $SERVICE_NAME started (PID: $!)"
    
    deactivate
    cd - >/dev/null
    echo "---------------------------------------"
}

# -----------------------------
# 2. Start Invoice-Matching Service
# -----------------------------
start_service "Invoice-Matching" "./DWHAI-invoice-processing-microservice"

# -----------------------------
# 3. Start ERP-Integration Service
# -----------------------------
start_service "ERP-Integration" "./DWHAI-erp-integration-microservice"

# -----------------------------
# 4. Start Auth Service
# -----------------------------
start_service "Auth-Service" "./DWHAI-auth-microservice"

echo "All microservices started manually!"
echo "======================================="
