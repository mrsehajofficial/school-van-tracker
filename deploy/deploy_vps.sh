#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "========================================"
echo "  School Van Tracker — VPS Setup & Start"
echo "========================================"

# 1. Install Docker + Compose plugin if not installed (Ubuntu/Debian)
if ! command -v docker >/dev/null 2>&1; then
  echo "[1/4] Installing Docker..."
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker "$USER" || true
  echo "Docker installed. If you hit permission errors, re-login or run with sudo."
fi

# 2. Ensure persistent data and secrets directories exist
echo "[2/4] Preparing ./data and ./secrets directories..."
mkdir -p "$ROOT_DIR/data" "$ROOT_DIR/secrets"

# 3. Ensure backend/.env exists
if [[ ! -f "$ROOT_DIR/backend/.env" ]]; then
  cp "$ROOT_DIR/backend/.env.example" "$ROOT_DIR/backend/.env"
  echo ""
  echo "Created backend/.env from template."
  echo "IMPORTANT: Edit backend/.env to set strong ADMIN_PIN and DEFAULT_DRIVER_PIN!"
  echo "  nano backend/.env"
  echo ""
fi

# 4. Warn if Firebase service account key is missing
if [[ ! -f "$ROOT_DIR/secrets/firebase-service-account.json" ]]; then
  echo "Note: ./secrets/firebase-service-account.json not found yet."
  echo "  Copy your rotated Firebase service account JSON there for background push alerts."
fi

# 5. Build & start container(s)
echo "[3/4] Building and starting containers..."
if [[ "${1:-}" == "--https" ]]; then
  if [[ -z "${DOMAIN:-}" ]]; then
    echo "ERROR: Pass DOMAIN=van.yourdomain.com ./deploy/deploy_vps.sh --https"
    exit 1
  fi
  DOMAIN="$DOMAIN" docker compose --profile https up -d --build
else
  docker compose up -d --build
fi

echo "[4/4] Waiting for health check..."
sleep 3
if curl -fsS http://127.0.0.1:8000/health; then
  echo ""
  echo ""
  echo "VPS deployment is LIVE!"
  echo "  • Health      : http://<YOUR_VPS_IP>:8000/health"
  echo "  • Admin Panel : http://<YOUR_VPS_IP>:8000/admin"
  echo "  • Logs        : docker compose logs -f api"
else
  echo "Server is still starting — check logs with: docker compose logs -f api"
fi
