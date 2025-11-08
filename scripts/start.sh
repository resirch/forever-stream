#!/bin/bash

# Forever Stream Startup Script

# Don't exit on errors - let the Python app handle them
set +e

echo "Starting Forever Stream..."

# Start Xvfb (virtual display) for headless operation
echo "Starting Xvfb..."
# Remove any existing lock file
rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1920x1080x24 -ac +extension GLX +render -noreset &
XVFB_PID=$!

# Wait for Xvfb to be ready
sleep 2

export DISPLAY=:99

# Start a window manager (fluxbox) to manage browser windows
echo "Starting window manager..."
fluxbox &
FLUXBOX_PID=$!
sleep 2

# Start the main application (which will launch browser after overlay server starts)
echo "Starting main application..."
cd /app
export PYTHONPATH=/app:$PYTHONPATH
python3 -m src.main

# Cleanup on exit
cleanup() {
    echo "Shutting down..."
    kill $FLUXBOX_PID 2>/dev/null || true
    kill $XVFB_PID 2>/dev/null || true
    exit 0
}

trap cleanup SIGTERM SIGINT

wait
