# ChessCoach — Cloud Deployment & Mobile PWA Playbook

Deploy ChessCoach on an always-on cloud server with automatic HTTPS, personal passphrase authentication (`AUTH_MODE=password`), portable multi-arch (`linux/arm64` + `linux/amd64`) containers, and an installable iOS / Android Progressive Web App.

---

## Architecture Overview

`docker-compose.prod.yml` runs four hardened containers:

- **`db`** (`postgres:16-alpine`) — internal Docker network only (**port 5432 is never exposed publicly**).
- **`backend`** (FastAPI + interactive Stockfish, non-root `chesscoach` user) — internal only, fail-closed `AUTH_MODE=password`, automatic Alembic migrations on boot.
- **`worker`** (dedicated background Stockfish worker) — internal only, isolated from HTTP auth secrets.
- **`web`** (Caddy 2 serving static Vite production build + `/api/*` reverse proxy) — the **only** container exposing ports `80` and `443`, with automatic Let's Encrypt HTTPS.

---

## Option 1 — Oracle Cloud (OCI) Always Free ARM64 (`$0/mo`, Recommended)

Oracle Cloud's Always Free tier offers up to **4 Ampere A1 ARM64 OCPUs and 24 GB RAM** (`2 OCPU / 12 GB RAM` is already blazing fast for Stockfish).

### 1.1 Provision the ARM64 VM

1. Create an OCI account and launch an **Ubuntu 24.04 (or 22.04) Minimal aarch64** instance using shape **VM.Standard.A1.Flex** (`2 OCPU`, `12 GB RAM`, `50 GB` boot volume).
   - **Capacity tip**: Free-tier regions occasionally report *"Out of host capacity"* on A1 shapes. Upgrading your OCI account to **Pay-As-You-Go (PAYG)** unlocks full A1 capacity while keeping all Always Free resources strictly **`$0/mo`** as long as you stay within `4 OCPU / 24 GB RAM / 200 GB block storage` (set a `$1` budget alert in OCI Billing for peace of mind).
2. Point a DNS `A` record at your VM's public IPv4 address (for example: `chess.yourdomain.com -> <VM_PUBLIC_IP>`).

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

Build the backend image once directly with `docker build` (before `.env.prod` secrets are populated) so you can run the built-in credential helper without installing Python on the host:

```bash
docker build -t chesscoach-backend ./backend
```

Generate your URL-safe database password, session signing secret, and `$`-free scrypt passphrase hash:

```bash
# 1) URL-safe POSTGRES_PASSWORD (no /, @, :, #, % that break DATABASE_URL)
openssl rand -hex 24

# 2) 256-bit AUTH_SESSION_SECRET
docker run --rm chesscoach-backend python -m app.auth_cli generate-secret

# 3) $-free scrypt AUTH_PASSWORD_HASH (interactive prompt, >= 12 chars)
docker run --rm -it chesscoach-backend python -m app.auth_cli hash-password
```

Edit `.env.prod` and fill in:
- `APP_SITE_ADDRESS=chess.yourdomain.com`
- `POSTGRES_PASSWORD=<generated hex password>`
- `AUTH_PASSWORD_HASH=<scrypt:16384:8:1:...>`
- `AUTH_SESSION_SECRET=<generated secret>`
- `CHESSCOM_USER_AGENT="ChessCoach/1.0 (contact: you@yourdomain.com)"`
- Optional: `GEMINI_API_KEY=...` (or leave blank for the 100% deterministic zero-key baseline)

### 1.5 Launch with Automatic HTTPS

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

Caddy automatically obtains and renews a Let's Encrypt TLS certificate for `https://chess.yourdomain.com` and stores it persistently in the `caddy_data` volume. Visit `https://chess.yourdomain.com` and sign in with your passphrase.

---

## Option 2 — Low-RAM 1 GB Cloud VM (AWS Free Plan / Azure `B1s` / GCP `e2-micro`) or Hetzner VPS

ChessCoach builds natively for both `linux/amd64` and `linux/arm64`.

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

*(If you want an inexpensive paid VPS with zero capacity hunting, **Hetzner Cloud `CAX11`** ARM64 — 2 vCPU, 4 GB RAM, ~€4/mo — runs the full stack comfortably with `STOCKFISH_THREADS=2` and `STOCKFISH_HASH_MB=128`.)*

---

## Option 3 — Zero-Port Home Hosting via Cloudflare Tunnel (`$0/mo`)

Run ChessCoach on a home PC, Mac, mini-PC, or Raspberry Pi without opening any router ports:

1. In `.env.prod`, configure HTTP-only loopback binding and tell Caddy to trust Docker/private proxy headers from `cloudflared`:

```env
APP_SITE_ADDRESS=:80
HTTP_BIND=127.0.0.1
HTTP_PORT=8080
HTTPS_BIND=127.0.0.1
HTTPS_PORT=8443
CADDY_TRUSTED_PROXIES=private_ranges
AUTH_COOKIE_SECURE=true
AUTH_ALLOWED_ORIGINS=https://chess.yourdomain.com
```

2. Start the production stack locally:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

3. Point a Cloudflare Tunnel public hostname (`chess.yourdomain.com`) to `http://127.0.0.1:8080`:

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

*(For a persistent named tunnel, configure the route `chess.yourdomain.com -> http://127.0.0.1:8080` in Cloudflare Zero Trust Dashboard. Cloudflare terminates HTTPS at the edge and sends `X-Forwarded-Proto: https` and `X-Forwarded-For`, which Caddy preserves via `CADDY_TRUSTED_PROXIES=private_ranges` so `AUTH_COOKIE_SECURE=true` and CSRF Origin checks work seamlessly.)*

---

## Migrating Your Existing Local 5,500+ Analyzed Games

Move your entire local PostgreSQL database (games, Stockfish plies, patterns, coaching threads, and mistake drills) without re-analyzing a single game:

### 1. Back Up Your Local Machine

From your local ChessCoach directory (with local `docker compose` running):

```bash
./scripts/backup-db.sh --compose-file docker-compose.yml --output-dir ./backups
```

Note the printed row counts (`games`, `game_plies`, `training_drills`, `linked_accounts`) and generated `.dump` + `.dump.sha256` files.

### 2. Copy Backup & Checksum to Your Cloud Server

```bash
ssh ubuntu@<VM_IP> "mkdir -p ~/chesscoach/backups"
scp ./backups/chesscoach_*.dump ./backups/chesscoach_*.dump.sha256 ubuntu@<VM_IP>:~/chesscoach/backups/
```

### 3. Verify & Restore on the Cloud Server

```bash
cd ~/chesscoach
./scripts/restore-db.sh ./backups/chesscoach_<TIMESTAMP>.dump \
  --compose-file docker-compose.prod.yml \
  --env-file .env.prod
```

- If the target database already contains games, `restore-db.sh` refuses to overwrite until you explicitly pass `--force`.
- The script automatically verifies the SHA-256 checksum, stops `worker` and `backend`, terminates lingering DB connections, restores atomically, runs `alembic upgrade head`, restarts `backend` and `worker`, and prints verified row counts matching your local machine.

---

## Installing ChessCoach as a Phone App (Mobile PWA)

### iPhone / iPad (iOS Safari)
1. Open `https://chess.yourdomain.com` in **Safari** (not an in-app browser).
2. Sign in with your personal passphrase (stays signed in for 30 days).
3. Tap the **Share** button (square with up arrow) → **Add to Home Screen** → **Add**.
4. Launch **ChessCoach** from your Home Screen — it opens full-screen with the Sightline Knight icon, `#121110` Warm Study Room status bar, and proper notch / home-indicator safe-area padding.

### Android (Chrome)
1. Open `https://chess.yourdomain.com` in **Chrome**.
2. Tap the **Install app** prompt (or tap `⋮` menu → **Add to Home screen → Install**).
3. Launch **ChessCoach** from your app drawer or Home Screen as a standalone app.

> **Privacy note**: ChessCoach's Service Worker strictly bypasses `/api` and `/api/*` (network-only). Private game, analysis, and coaching responses are never written to browser Cache Storage.

---

## Upgrading & Rotating Credentials

### Pulling Updates (Manual)

```bash
cd ~/chesscoach
./scripts/backup-db.sh --compose-file docker-compose.prod.yml --env-file .env.prod
git pull --ff-only
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build backend worker web
```

### Automatic CI/CD Deployment (GitHub Actions)

`.github/workflows/ci-deploy.yml` runs full backend (`ruff` + `pytest` with Stockfish), frontend (`tsc` + `vitest` + `vite build`), shell script, and Caddyfile validation on every push/PR to `main`. Once all checks pass on `main`, it automatically deploys to your VM over SSH (never touching `db` or `.env.prod`).

To enable auto-deploy, add these 3 secrets in your GitHub repository under **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
|---|---|
| `OCI_HOST` | Your VM's public IPv4 address (e.g. `130.110.122.103`) |
| `OCI_USER` | `ubuntu` |
| `OCI_SSH_KEY` | Full contents of `~/.ssh/oci-chesscoach.key` (including `-----BEGIN ...-----` and `-----END ...-----`) |

*(Optional: set `OCI_APP_DIR` if you cloned outside `~/chesscoach`. If the 3 secrets are unset, CI still runs and passes cleanly while skipping the deploy step.)*

### Rotating Your Passphrase or Signing Out All Devices

ChessCoach binds session cookies cryptographically to **both** `AUTH_SESSION_SECRET` and `AUTH_PASSWORD_HASH`. To immediately sign out every device (for example, if you lose a phone):

1. Generate a new `AUTH_SESSION_SECRET` (or new `AUTH_PASSWORD_HASH`) using `python -m app.auth_cli`.
2. Update `.env.prod`.
3. Recreate `backend`:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --force-recreate backend
```

Every previously issued cookie becomes immediately invalid.


---

## Switching to Invite-Only Multi-User Beta (`AUTH_MODE=multiuser`)

You can upgrade your personal deployment to invite-only multi-user mode with zero data loss — your existing 5,500+ analyzed games stay intact under your Admin account.

### 1. Generate a BYOK Encryption Key

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T backend \
  python -m app.auth_cli generate-byok-key
```

### 2. Configure Email Delivery (Gmail App Password or Resend)

- **Gmail SMTP (works immediately with no custom domain):**
  1. Enable 2-Step Verification on your Google account, then create a 16-character **App Password** under Google Account → Security → App passwords.
  2. Set in `.env.prod`:
     ```env
     EMAIL_PROVIDER=smtp
     EMAIL_FROM="ChessCoach <yourname@gmail.com>"
     SMTP_HOST=smtp.gmail.com
     SMTP_PORT=587
     SMTP_USERNAME=yourname@gmail.com
     SMTP_PASSWORD=<16-char-app-password>
     SMTP_USE_TLS=true
     ```
- **Resend HTTPS API (recommended once you have a custom domain):**
  ```env
  EMAIL_PROVIDER=resend
  EMAIL_FROM="ChessCoach <no-reply@yourdomain.com>"
  RESEND_API_KEY=re_...
  ```

### 3. Enable Multi-User Mode & Promote Your Existing Account to Admin

1. Update `.env.prod`:
   ```env
   AUTH_MODE=multiuser
   APP_PUBLIC_URL=https://your-live-domain
   ADMIN_NOTIFY_EMAIL=yourname@gmail.com
   BYOK_ENCRYPTION_KEY=<output-from-step-1>
   MEMBER_DAILY_AI_QUOTA=20
   MEMBER_MAX_QUEUED_JOBS=25
   MEMBER_MAX_SYNC_ARCHIVES=24
   MEMBER_MAX_SYNC_GAMES=2000
   ```
2. Rebuild and start (runs migration `0009_invite_only_multiuser` automatically):
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build backend worker web
   ```
3. Promote your existing `local` owner row (preserving all your games, drills, and coaching history) to Admin:
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod exec backend \
     python -m app.auth_cli setup-admin --email yourname@gmail.com --display-name "Your Name"
   ```
4. Sign in with your email and password, then open **Account menu → Admin Console** to review invite requests, send direct invites, copy fallback single-use links, or manage member quotas.
