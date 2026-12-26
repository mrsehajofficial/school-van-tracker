# VPS Deployment Guide (Ubuntu / Debian)

This backend runs as a single self-contained **Docker Compose** stack with persistent SQLite storage (`./data/school_van.db`), optional automatic HTTPS/WSS via **Caddy**, and FCM HTTP v1 push notifications.

## 1. Upload or Clone onto Your VPS

```bash
git clone https://github.com/mrsehajofficial/school-van-tracker.git
cd school-van-tracker
```

*(Or upload the folder with `scp -r` / FileZilla / WinSCP.)*

## 2. Configure Secrets

1. Copy the env template and set strong PINs:
   ```bash
   cp backend/.env.example backend/.env
   nano backend/.env
   ```
   Change at least:
   - `ADMIN_PIN`
   - `DEFAULT_DRIVER_PIN`

2. Create `./secrets/` and place your **rotated** Firebase service account key there:
   ```bash
   mkdir -p secrets
   nano secrets/firebase-service-account.json
   ```
   *(Paste your JSON, save, and exit. `backend/.env` already points to `/secrets/firebase-service-account.json`.)*

## 3. Start the Server

### Option A — Quick Start (IP + Port `8000`)
```bash
chmod +x deploy/deploy_vps.sh
./deploy/deploy_vps.sh
```
Open firewall port `8000`:
```bash
sudo ufw allow 8000/tcp
```
URLs:
- Health: `http://<YOUR_VPS_IP>:8000/health`
- Admin Panel: `http://<YOUR_VPS_IP>:8000/admin`

### Option B — Production with Domain + Free Automatic HTTPS/WSS
Point your domain's DNS `A` record to your VPS IP, open ports `80` & `443`, then run:
```bash
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
DOMAIN=van.yourdomain.com ./deploy/deploy_vps.sh --https
```
URLs:
- Health: `https://van.yourdomain.com/health`
- Admin Panel: `https://van.yourdomain.com/admin`
- WebSocket: `wss://van.yourdomain.com/ws` *(handled automatically by Caddy)*

## 4. Common Commands

```bash
# View live logs
docker compose logs -f api

# Restart after editing backend/.env
docker compose restart api

# Update to latest GitHub code (keeps your database & secrets safe)
git pull
docker compose up -d --build

# Backup your SQLite database
cp data/school_van.db "data/backup-$(date +%F).db"

# Stop server
docker compose down
```

## 5. Non-Docker Alternative (Plain Python + systemd)

If your VPS cannot run Docker:
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env (set DATABASE_PATH=/var/lib/school_van/school_van.db and FCM_SERVICE_ACCOUNT_PATH)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*"
```
