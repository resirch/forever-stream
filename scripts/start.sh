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

# Start PulseAudio for audio capture
echo "Starting PulseAudio..."
# Set PulseAudio environment variables
export PULSE_RUNTIME_PATH=/tmp/pulse-runtime
mkdir -p $PULSE_RUNTIME_PATH
export PULSE_STATE_PATH=/tmp/pulse-state
mkdir -p $PULSE_STATE_PATH

# Start PulseAudio in daemon mode
pulseaudio --start --system=false --disallow-exit --exit-idle-time=-1 --log-target=syslog &
PULSEAUDIO_PID=$!
sleep 3

# Verify PulseAudio is running
if ! pulseaudio --check; then
    echo "Warning: PulseAudio failed to start, continuing without audio"
else
    echo "PulseAudio started successfully"
    # Create a null sink for capturing all audio
    pactl load-module module-null-sink sink_name=stream_sink sink_properties=device.description="Stream_Sink" || true
    # Set it as default so all applications (including browser) use it
    pactl set-default-sink stream_sink || true
    # Verify stream_sink was created
    if pactl list short sinks | grep -q stream_sink; then
        echo "Audio routing configured: stream_sink created and set as default"
    else
        echo "Warning: stream_sink may not have been created properly"
    fi
fi

# Start a window manager (fluxbox) to manage browser windows
echo "Starting window manager..."
fluxbox &
FLUXBOX_PID=$!
sleep 2

# Hide cursor before the browser launches so it never appears on stream
echo "Hiding cursor..."
pkill -f unclutter 2>/dev/null || true
unclutter -idle 0.01 -root -noevents &
xdotool mousemove --screen 0 3000 3000 2>/dev/null || true

# Start the main application (which will launch browser after overlay server starts)
echo "Starting main application..."
cd /app
export PYTHONPATH=/app:$PYTHONPATH
python3 -m src.main

# Cleanup on exit
cleanup() {
    echo "Shutting down..."
    pulseaudio --kill 2>/dev/null || true
    kill $PULSEAUDIO_PID 2>/dev/null || true
    kill $FLUXBOX_PID 2>/dev/null || true
    kill $XVFB_PID 2>/dev/null || true
    exit 0
}

trap cleanup SIGTERM SIGINT

wait
