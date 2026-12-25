FROM ubuntu:22.04

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies (FFmpeg-based streaming, no OBS required)
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-dev \
    xvfb \
    x11vnc \
    fluxbox \
    ffmpeg \
    pulseaudio \
    xdotool \
    wmctrl \
    unclutter \
    tzdata \
    libnss3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    wget \
    bzip2 \
    xz-utils \
    gnupg \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Download and install Firefox manually (apt version is snap wrapper, doesn't work in Docker)
RUN ARCH=$(dpkg --print-architecture) && \
    if [ "$ARCH" = "arm64" ]; then \
        echo "Downloading Firefox for ARM64..." && \
        cd /tmp && \
        wget -L --progress=dot:giga --timeout=60 --tries=3 \
            "https://download.mozilla.org/?product=firefox-latest-ssl&os=linux64-aarch64&lang=en-US" \
            -O firefox.tar.xz && \
        if [ -f firefox.tar.xz ] && [ -s firefox.tar.xz ]; then \
            FILE_SIZE=$(stat -c%s firefox.tar.xz 2>/dev/null || echo 0) && \
            echo "Downloaded file size: $FILE_SIZE bytes" && \
            if [ "$FILE_SIZE" -gt 1000000 ]; then \
                echo "Extracting Firefox..." && \
                tar -xJf firefox.tar.xz && \
                if [ -d firefox ] && [ -f firefox/firefox ]; then \
                    mv firefox /opt/firefox && \
                    chmod +x /opt/firefox/firefox && \
                    ln -sf /opt/firefox/firefox /usr/local/bin/firefox && \
                    rm -f firefox.tar.xz && \
                    echo "Firefox installed to /opt/firefox" && \
                    /opt/firefox/firefox --version || echo "Firefox version check failed"; \
                else \
                    echo "ERROR: Firefox extraction failed - firefox directory or binary not found"; \
                    ls -la /tmp/ 2>&1 || true; \
                fi; \
            else \
                echo "ERROR: Downloaded file too small ($FILE_SIZE bytes) or wrong type ($FILE_TYPE)"; \
                echo "First 200 bytes of file:"; \
                head -c 200 firefox.tar.xz 2>/dev/null | cat -A || true; \
                echo ""; \
            fi; \
        else \
            echo "ERROR: Firefox download failed - file not found or empty"; \
        fi && \
        echo "Installing Firefox dependencies..." && \
        apt-get update && apt-get install -y \
            libgtk-3-0 \
            libdbus-glib-1-2 \
            libxt6 \
            libx11-xcb1 \
            libxcomposite1 \
            libxdamage1 \
            libxfixes3 \
            libxrandr2 \
            libasound2 \
            libpango-1.0-0 \
            libcairo2 \
            libgdk-pixbuf2.0-0 \
            libglib2.0-0 \
            libxss1 \
            file \
            || true && \
        rm -rf /var/lib/apt/lists/*; \
    else \
        echo "Installing Firefox from apt for $ARCH..." && \
        apt-get update && apt-get install -y firefox-esr || apt-get install -y firefox || true && \
        rm -rf /var/lib/apt/lists/*; \
    fi

# Suppress Firefox first-run / welcome dialogs via enterprise policy
RUN mkdir -p /opt/firefox/distribution && \
    printf '%s\n' '{"policies":{"OverrideFirstRunPage":"","DisableTelemetry":true}}' \
    > /opt/firefox/distribution/policies.json

# Set working directory
WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create necessary directories
RUN mkdir -p logs overlays

# Set display for headless operation
ENV DISPLAY=:99

# Expose ports (overlay server only, no OBS WebSocket)
EXPOSE 8080

# Start script
WORKDIR /app
CMD ["/bin/bash", "/app/scripts/start.sh"]

