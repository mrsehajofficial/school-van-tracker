#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
APP_DIR="$ROOT_DIR/app"
PORT="${PORT:-8000}"
VENV_DIR="${VENV_DIR:-$HOME/.cache/school_van_venv}"

detect_lan_ip() {
  python3 - <<'PY' 2>/dev/null || echo "127.0.0.1"
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("8.8.8.8", 80))
    print(s.getsockname()[0])
except Exception:
    print("127.0.0.1")
finally:
    s.close()
PY
}

LAN_IP="$(detect_lan_ip)"
BACKEND_PID=""

cleanup() {
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo ""
    echo "Stopping backend (PID $BACKEND_PID)..."
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "========================================"
echo "  School Van Tracker — Local Dev Runner"
echo "========================================"

# 1. Setup & start Python FastAPI backend
cd "$BACKEND_DIR"
if [[ ! -f "$VENV_DIR/bin/activate" ]]; then
  echo "[1/3] Creating Python virtual environment at $VENV_DIR ..."
  mkdir -p "$(dirname "$VENV_DIR")"
  python3 -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
echo "[2/3] Ensuring backend dependencies are installed..."
pip install -q -r requirements.txt

echo "[3/3] Starting backend on http://0.0.0.0:$PORT ..."
uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --reload &
BACKEND_PID=$!

echo ""
echo "Backend is running!"
echo "  • On this computer : http://127.0.0.1:$PORT/health"
echo "  • Android Emulator : http://10.0.2.2:$PORT"
echo "  • Real phone (WiFi): http://$LAN_IP:$PORT  (paste in app -> Server Settings)"
echo ""

# 2. Run Flutter app if installed
if command -v flutter >/dev/null 2>&1; then
  cd "$APP_DIR"

  # Generate missing Android/Gradle scaffold (preserves custom AndroidManifest.xml & google-services.json)
  if [[ ! -f android/gradlew ]]; then
    echo "Generating missing Android Gradle scaffold..."
    rm -rf /tmp/flutter_scaffold
    mkdir -p /tmp/flutter_scaffold
    (cd /tmp/flutter_scaffold && flutter create --platforms=android --org com.schoolbus school_van_app)
    cp -rn /tmp/flutter_scaffold/school_van_app/android/. android/
    rm -rf /tmp/flutter_scaffold
  fi

  # Enable Google Services plugin if google-services.json is present
  if [[ -f android/app/google-services.json ]]; then
    python3 - <<'PY'
from pathlib import Path
for fname, line in [
    ("android/settings.gradle.kts", '    id("com.google.gms.google-services") version "4.4.2" apply false'),
    ("android/settings.gradle", '    id "com.google.gms.google-services" version "4.4.2" apply false'),
    ("android/app/build.gradle.kts", '    id("com.google.gms.google-services")'),
    ("android/app/build.gradle", '    id "com.google.gms.google-services"'),
]:
    p = Path(fname)
    if p.exists():
        text = p.read_text()
        if "com.google.gms.google-services" not in text and "plugins {" in text:
            p.write_text(text.replace("plugins {", "plugins {\n" + line, 1))
PY
  fi

  # Enable core library desugaring required by flutter_local_notifications
  python3 - <<'PY'
from pathlib import Path
p = Path("android/app/build.gradle.kts")
if p.exists():
    text = p.read_text()
    if "isCoreLibraryDesugaringEnabled" not in text:
        text = text.replace(
            "compileOptions {",
            "compileOptions {\n        isCoreLibraryDesugaringEnabled = true",
            1,
        )
    if "desugar_jdk_libs" not in text:
        text += '\ndependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")\n}\n'
    p.write_text(text)
PY

  echo "Starting Flutter app..."
  flutter pub get
  if [[ "${1:-}" == "--build-apk" ]]; then
    flutter build apk --release
    echo "APK built at: $APP_DIR/build/app/outputs/flutter-apk/app-release.apk"
    wait "$BACKEND_PID"
  else
    flutter run
  fi
else
  echo "Note: 'flutter' is not installed on this machine, so only the backend is running."
  echo "Press Ctrl+C to stop the backend."
  wait "$BACKEND_PID"
fi
