#!/bin/bash
# VoxtraML 1.0 Studio Launcher for macOS (Apple Silicon M1/M2/M3/M4 & Intel)
# Double-click this file in Finder to start the local Neural Voice + WORLD + JALI/FACS/ARKit engine.

set -euo pipefail
cd "$(dirname "$0")"

# Ensure Homebrew & standard tool paths are available when launched from Finder
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

echo "============================================================"
echo "  VoxtraML 1.0 Studio — Neural Speech + JALI / FACS / ARKit"
echo "============================================================"

# Prefer Homebrew Python or python3 on PATH
PYTHON_BIN=""
for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ]; then
    PYTHON_BIN="$cand"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "Error: python3 not found. Please install Python 3.10+ (e.g., brew install python)."
  read -r -p "Press Enter to exit..."
  exit 1
fi

# Note MP3 decoder availability (macOS built-in afconvert works with zero Homebrew deps!)
if command -v ffmpeg >/dev/null 2>&1; then
  echo "Audio decoder: ffmpeg ($(command -v ffmpeg))"
elif command -v afconvert >/dev/null 2>&1; then
  echo "Audio decoder: macOS built-in afconvert (no Homebrew ffmpeg needed)"
else
  echo "Audio decoder: librosa fallback"
fi

# Create/reuse local virtual environment
VENV_DIR=".venv"
if [ ! -d "$VENV_DIR" ]; then
  echo "Creating local Python virtual environment ($VENV_DIR)..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

# Install required packages only if missing
if ! python3 -c "import edge_tts, pyworld, parselmouth, soundfile, librosa, numpy, lxml" >/dev/null 2>&1; then
  echo "Installing required Python packages (first run only)..."
  python3 -m pip install --upgrade pip >/dev/null
  python3 -m pip install -r requirements.txt
fi

HOST="127.0.0.1"
PORT="8765"
URL="http://${HOST}:${PORT}/text-to-voxtraml.html"

echo ""
echo "Starting VoxtraML Studio at ${URL} ..."
echo "(Keep this Terminal window open while using the webapps. Press Ctrl+C to stop.)"
echo ""

python3 voxtraml_studio.py --host "$HOST" --port "$PORT" &
SERVER_PID=$!

cleanup() {
  if kill -0 "$SERVER_PID" >/dev/null 2>&1; then
    kill "$SERVER_PID" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT INT TERM

# Wait until /api/health responds before opening browser
READY=0
for _ in $(seq 1 30); do
  if curl -fsS "http://${HOST}:${PORT}/api/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 0.5
done

if [ "$READY" -eq 1 ]; then
  echo "Studio Engine Online! Opening ${URL} ..."
  if command -v open >/dev/null 2>&1; then
    open "$URL"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
else
  echo "Warning: Server did not respond to /api/health within 15s. Check output above."
fi

wait "$SERVER_PID"
