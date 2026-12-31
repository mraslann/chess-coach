# Chess Study Room — Cloud Deployment & Mobile PWA Playbook

Deploy **Chess Study Room** (`chessstudyroom.com`) on an always-on cloud server with automatic HTTPS, personal or invite-only multi-user authentication, portable multi-arch (`linux/arm64` + `linux/amd64`) containers, Resend email delivery, GitHub Actions CI/CD, and an installable iOS / Android Progressive Web App.

---

## Architecture Overview

`docker-compose.prod.yml` runs four hardened containers:

- **`db`** (`postgres:16-alpine`) — internal Docker network only (**port 5432 is never exposed publicly**).
- **`backend`** (FastAPI + interactive Stockfish, non-root `chesscoach` user) — internal only, fail-closed auth (`password` or `multiuser`), automatic Alembic migrations on boot.
- **`worker`** (dedicated background Stockfish worker) — internal only, isolated from HTTP auth secrets.
- **`web`** (Caddy 2 serving static Vite production build + `/api/*` reverse proxy + `www` → apex redirect) — the **only** container exposing ports `80` and `443`, with automatic Let's Encrypt HTTPS.

---

## Option 1 — Oracle Cloud (OCI) Always Free ARM64 (`$0/mo`, Recommended)

Oracle Cloud's Always Free tier offers up to **4 Ampere A1 ARM64 OCPUs and 24 GB RAM** (`2 OCPU / 12 GB RAM` is fast for Stockfish).

### 1.1 Provision the ARM64 VM & DNS

1. Create an OCI account and launch an **Ubuntu 24.04 (or 22.04) Minimal aarch64** instance using shape **VM.Standard.A1.Flex** (`2 OCPU`, `12 GB RAM`, `50 GB` boot volume).
   - **Capacity tip:** Free-tier regions occasionally report *"Out of host capacity"* on A1 shapes. Upgrading your OCI account to **Pay-As-You-Go (PAYG)** unlocks full A1 capacity while keeping all Always Free resources **`$0/mo`** as long as you stay within `4 OCPU / 24 GB RAM / 200 GB block storage` (set a `$1` budget alert in OCI Billing).
2. In your DNS provider (e.g., Cloudflare DNS), add `A` records pointing to your VM's public IPv4 address:
   - `@` (`chessstudyroom.com`) → `<VM_PUBLIC_IP>` (**DNS only / grey cloud**)
   - `www` (`www.chessstudyroom.com`) → `<VM_PUBLIC_IP>` (**DNS only / grey cloud**)
   - **Cloudflare Proxy note:** Leave records on **DNS only** while Caddy manages Let's Encrypt TLS directly. If you enable Cloudflare orange-cloud proxy later, set Cloudflare **SSL/TLS → Full (strict)** (never *Flexible*) and add Cloudflare's IP ranges to `CADDY_TRUSTED_PROXIES` so FastAPI rate limiting sees real visitor IPs.

### 1.2 Open Ports `80` and `443` (OCI Security List + Ubuntu Firewall)

1. In OCI Console → **Networking → Virtual Cloud Networks → Security Lists → Default Security List**, add two Ingress Rules:
   - Source `0.0.0.0/0`, TCP destination port `80`
   - Source `0.0.0.0/0`, TCP destination port `443`
2. SSH into the VM and open ports `80`/`443` inside Ubuntu (**OCI Ubuntu images ship with restrictive `iptables` rules by default**):

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

*(If you enabled `ufw`, also run `sudo ufw allow 80/tcp && sudo ufw allow 443/tcp`.)*

### 1.3 Install Docker Engine & Compose Plugin

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker
docker --version && docker compose version
```

### 1.4 Clone & Configure `.env.prod`

```bash
git clone <your-repo-url> ~/chesscoach
cd ~/chesscoach
cp .env.prod.example .env.prod
chmod 600 .env.prod
```

Build the backend image once so you can run the built-in credential helper without installing Python on the host:

```bash
docker build -t chesscoach-backend ./backend
```

Generate your URL-safe database password, session signing secret, and (for single-user `password` mode) `$`-free scrypt passphrase hash:

```bash
# 1) URL-safe POSTGRES_PASSWORD (no /, @, :, #, % that break DATABASE_URL)
openssl rand -hex 24

# 2) 256-bit AUTH_SESSION_SECRET
docker run --rm chesscoach-backend python -m app.auth_cli generate-secret

# 3) Optional for AUTH_MODE=password: $-free scrypt AUTH_PASSWORD_HASH (>= 12 chars)
docker run --rm -it chesscoach-backend python -m app.auth_cli hash-password
```

Edit `.env.prod` and set your core domain and credentials:

```env
# Multi-host Caddy syntax REQUIRES a space after the comma:
APP_SITE_ADDRESS="chessstudyroom.com, www.chessstudyroom.com"
APP_PUBLIC_URL="https://chessstudyroom.com"
CORS_ORIGINS="https://chessstudyroom.com"
AUTH_ALLOWED_ORIGINS="https://chessstudyroom.com"

POSTGRES_PASSWORD=<generated hex password>
AUTH_SESSION_SECRET=<generated secret>
CHESSCOM_USER_AGENT="ChessStudyRoom/1.0 (contact: you@yourdomain.com)"
# Optional: GEMINI_API_KEY=... (or leave blank for the deterministic zero-key baseline)
```

> **Caddy multi-host gotcha:** Always include a **space after the comma** in `APP_SITE_ADDRESS="chessstudyroom.com, www.chessstudyroom.com"`. Without the space, Caddy fails to parse the site address. `deploy/Caddyfile` automatically redirects `https://www.chessstudyroom.com/*` permanently to `https://chessstudyroom.com/*`.

### 1.5 Launch with Automatic HTTPS

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

Caddy automatically obtains and renews Let's Encrypt TLS certificates for both apex and `www` and stores them persistently in the `caddy_data` volume.

---

## Option 2 — Low-RAM 1 GB Cloud VM (AWS Free Plan / Azure `B1s` / GCP `e2-micro`) or Hetzner VPS

Chess Study Room builds natively for both `linux/amd64` and `linux/arm64`.

### 2.1 Add a 2 GB Swapfile on 1 GB RAM VMs

Before running `docker compose up` on a 1 GB VM (`t4g.micro`, `B1s`, `e2-micro`), add 2 GB swap so `npm ci` / Vite build and Stockfish never trigger the Linux OOM killer:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### 2.2 Apply the Low-RAM Preset in `.env.prod`

```env
STOCKFISH_THREADS=1
STOCKFISH_HASH_MB=32
STOCKFISH_INTERACTIVE_THREADS=1
STOCKFISH_INTERACTIVE_HASH_MB=16
DB_MEM_LIMIT=256m
BACKEND_MEM_LIMIT=256m
WORKER_MEM_LIMIT=384m
WEB_MEM_LIMIT=128m
```

*(For an inexpensive paid VPS with zero capacity hunting, **Hetzner Cloud `CAX11`** ARM64 — 2 vCPU, 4 GB RAM, ~€4/mo — runs the full stack comfortably with `STOCKFISH_THREADS=2` and `STOCKFISH_HASH_MB=128`.)*

---

## Option 3 — Zero-Port Home Hosting via Cloudflare Tunnel (`$0/mo`)

Run Chess Study Room on a home PC, Mac, mini-PC, or Raspberry Pi without opening any router ports:

1. In `.env.prod`, configure HTTP-only loopback binding and tell Caddy to trust proxy headers from `cloudflared`:

```env
APP_SITE_ADDRESS=:80
HTTP_BIND=127.0.0.1
HTTP_PORT=8080
HTTPS_BIND=127.0.0.1
HTTPS_PORT=8443
CADDY_TRUSTED_PROXIES=private_ranges
AUTH_COOKIE_SECURE=true
AUTH_ALLOWED_ORIGINS=https://chessstudyroom.com
```

2. Start the production stack locally:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

3. Point a Cloudflare Tunnel public hostname to `http://127.0.0.1:8080`:

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

*(For a persistent named tunnel, configure the route in Cloudflare Zero Trust Dashboard. Cloudflare terminates HTTPS at the edge and sends `X-Forwarded-Proto: https` and `X-Forwarded-For`, which Caddy preserves via `CADDY_TRUSTED_PROXIES=private_ranges`.)*

---

## Invite-Only Multi-User Beta (`AUTH_MODE=multiuser`)

Upgrade a personal deployment to invite-only multi-user mode with zero data loss (existing games stay under your Admin account).

### 1. Generate a BYOK Encryption Key

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T backend \
  python -m app.auth_cli generate-byok-key
```

### 2. Configure Email Delivery (Resend Recommended, or Gmail SMTP)

- **Resend HTTPS API (recommended with a custom domain like `chessstudyroom.com`):**
  1. Add and verify your domain in [Resend](https://resend.com) (DKIM + SPF via Cloudflare DNS; optionally add a `_dmarc` TXT record `v=DMARC1; p=none;`).
  2. Create a Sending API key scoped to your domain.
  3. Set in `.env.prod` (and remove any unused `SMTP_*` variables):
     ```env
     EMAIL_PROVIDER=resend
     RESEND_API_KEY=re_...
     EMAIL_FROM="Chess Study Room <no-reply@chessstudyroom.com>"
     ```
- **Gmail SMTP (fallback when testing without a custom domain):**
  1. Enable 2-Step Verification and create a 16-character **App Password**.
  2. `EMAIL_FROM` must match your Gmail `SMTP_USERNAME` so Gmail DKIM passes:
     ```env
     EMAIL_PROVIDER=smtp
     EMAIL_FROM="Chess Study Room <yourname@gmail.com>"
     SMTP_HOST=smtp.gmail.com
     SMTP_PORT=587
     SMTP_USERNAME=yourname@gmail.com
     SMTP_PASSWORD=<16-char-app-password>
     SMTP_USE_TLS=true
     ```

### 3. Enable Multi-User Mode & Promote Your Account to Admin

1. Update `.env.prod`:
   ```env
   AUTH_MODE=multiuser
   APP_PUBLIC_URL="https://chessstudyroom.com"
   CORS_ORIGINS="https://chessstudyroom.com"
   AUTH_ALLOWED_ORIGINS="https://chessstudyroom.com"
   ADMIN_NOTIFY_EMAIL=yourname@gmail.com
   BYOK_ENCRYPTION_KEY=<output-from-step-1>
   MEMBER_DAILY_AI_QUOTA=20
   MEMBER_MAX_QUEUED_JOBS=25
   MEMBER_MAX_SYNC_ARCHIVES=24
   MEMBER_MAX_SYNC_GAMES=2000
   ```
2. Rebuild and start:
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build backend worker web
   ```
3. Promote your existing `local` owner row to Admin (preserving all games, drills, and coaching history):
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod exec backend \
     python -m app.auth_cli setup-admin --email yourname@gmail.com --display-name "Your Name"
   ```
4. Sign in with your email and password, then open **Account menu → Admin Console** to review invite requests, send invites, copy fallback single-use links, or manage member quotas.

---

## Backing Up & Migrating Your PostgreSQL Database

Move or back up your entire PostgreSQL archive (games, Stockfish plies, patterns, coaching threads, and drills):

### 1. Back Up

```bash
./scripts/backup-db.sh --compose-file docker-compose.prod.yml --env-file .env.prod --output-dir ./backups
```

*(For local dev backups, pass `--compose-file docker-compose.yml` without `--env-file`.)*

### 2. Copy Backup & Checksum to Another Server (if migrating)

```bash
ssh ubuntu@<VM_IP> "mkdir -p ~/chesscoach/backups"
scp ./backups/chesscoach_*.dump ./backups/chesscoach_*.dump.sha256 ubuntu@<VM_IP>:~/chesscoach/backups/
```

### 3. Verify & Restore

```bash
cd ~/chesscoach
./scripts/restore-db.sh ./backups/chesscoach_<TIMESTAMP>.dump \
  --compose-file docker-compose.prod.yml \
  --env-file .env.prod
```

- If the target database already contains games, `restore-db.sh` refuses to overwrite unless you pass `--force`.
- The script verifies the SHA-256 checksum, stops `worker` and `backend`, restores atomically, runs `alembic upgrade head`, restarts services, and prints verified row counts.

---

## Installing Chess Study Room as a Phone App (Mobile PWA)

### iPhone / iPad (iOS Safari)
1. Open `https://chessstudyroom.com` in **Safari** (not an in-app browser).
2. Sign in (session stays signed in for 30 days).
3. Tap **Share** → **Add to Home Screen** → **Add**.
4. Launch **Chess Study Room** from your Home Screen.

### Android (Chrome)
1. Open `https://chessstudyroom.com` in **Chrome**.
2. Tap **Install app** (or `⋮` menu → **Add to Home screen → Install**).
3. Launch **Chess Study Room** from your app drawer or Home Screen.

> **Privacy note:** The Service Worker strictly bypasses `/api` and `/api/*` (network-only). Private game, analysis, and coaching responses are never written to browser Cache Storage.

---

## Upgrading, CI/CD & Rotating Credentials

### Automatic CI/CD Deployment (GitHub Actions)

`.github/workflows/ci-deploy.yml` runs backend (`ruff` + `pytest` with Stockfish), frontend (`tsc` + `vitest` + `vite build`), shell script, and Caddyfile validation on every push/PR to `main`. When checks pass on `main`, it deploys to your VM over SSH (keeping `db` and `.env.prod` untouched).

Configure these repository secrets under **Settings → Secrets and variables → Actions**:

| Secret | Value |
|---|---|
| `OCI_HOST` | Your VM's public IPv4 address |
| `OCI_USER` | `ubuntu` |
| `OCI_SSH_KEY` | Full contents of your SSH private key |

*(Optional: set `OCI_APP_DIR` if cloned outside `~/chesscoach`.)*

### Pulling Updates Manually

```bash
cd ~/chesscoach
./scripts/backup-db.sh --compose-file docker-compose.prod.yml --env-file .env.prod
git pull --ff-only
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build backend worker web
```

### Signing Out All Devices (Secret Rotation)

To immediately invalidate every active session cookie:

1. Generate a new `AUTH_SESSION_SECRET` with `python -m app.auth_cli generate-secret`.
2. Update `.env.prod`.
3. Recreate `backend`:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --force-recreate backend
```
