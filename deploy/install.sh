#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/vantaspy}"
REPO_URL="${REPO_URL:-}"
ARCHIVE_URL="${ARCHIVE_URL:-}"
APP_USER="${APP_USER:-vantaspy}"
TZ_VALUE="${TZ_VALUE:-Europe/Moscow}"

if [ -z "$REPO_URL" ] && [ -z "$ARCHIVE_URL" ]; then
    echo "Укажите REPO_URL=https://github.com/user/repo.git или ARCHIVE_URL=https://.../vantaspy.tar.gz" >&2
    exit 1
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "Запустите от root: sudo bash install.sh" >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl

if ! id "$APP_USER" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
fi

if [ -n "$ARCHIVE_URL" ]; then
    rm -rf "$APP_DIR"
    mkdir -p "$APP_DIR"
    curl -fsSL "$ARCHIVE_URL" -o /tmp/vantaspy.tar.gz
    tar -xzf /tmp/vantaspy.tar.gz -C "$APP_DIR"
elif [ -d "$APP_DIR/.git" ]; then
    git -C "$APP_DIR" pull --quiet
else
    rm -rf "$APP_DIR"
    git clone --quiet "$REPO_URL" "$APP_DIR"
fi

cd "$APP_DIR"
mkdir -p "$APP_DIR/data"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"
git config --global --add safe.directory "$APP_DIR"

sudo -u "$APP_USER" python3 -m venv .venv
sudo -u "$APP_USER" .venv/bin/pip install --quiet --upgrade pip
sudo -u "$APP_USER" .venv/bin/pip install --quiet -r requirements.txt

if [ ! -f "$APP_DIR/.env" ]; then
    read -rsp "BOT_TOKEN: " BOT_TOKEN
    echo
    if [ -z "$BOT_TOKEN" ]; then
        echo "Токен пустой — прерываю" >&2
        exit 1
    fi
    umask 077
    cat > "$APP_DIR/.env" <<EOF
BOT_TOKEN=$BOT_TOKEN
DATA_KEY=$(openssl rand -hex 32)
DB_PATH=$APP_DIR/data/sentry.db
TIMEZONE=$TZ_VALUE
LOG_LEVEL=INFO
SUPPORT_USERNAME=
EOF
    unset BOT_TOKEN
fi
if ! grep -q '^DATA_KEY=.' "$APP_DIR/.env" 2>/dev/null; then
    printf 'DATA_KEY=%s\n' "$(openssl rand -hex 32)" | sudo -u "$APP_USER" tee -a "$APP_DIR/.env" >/dev/null
fi
chmod 600 "$APP_DIR/.env"
mkdir -p "$APP_DIR/data"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

cat > /etc/systemd/system/vantaspy.service <<EOF
[Unit]
Description=VantaSpy Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/python bot.py
Restart=always
RestartSec=5
EnvironmentFile=$APP_DIR/.env
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
LockPersonality=yes
ReadWritePaths=$APP_DIR/data $APP_DIR/backups

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/vantaspy-backup.service <<EOF
[Unit]
Description=Backup VantaSpy database

[Service]
Type=oneshot
User=$APP_USER
EnvironmentFile=$APP_DIR/.env
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/deploy/backup.py
ReadWritePaths=$APP_DIR/backups
EOF

cat > /etc/systemd/system/vantaspy-backup.timer <<'EOF'
[Unit]
Description=Daily VantaSpy database backup

[Timer]
OnCalendar=*-*-* 04:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now vantaspy-backup.timer
systemctl enable --now vantaspy.service

sleep 4
systemctl --no-pager --lines=5 status vantaspy.service || true
echo
echo "Готово. Логи: journalctl -u vantaspy -f"
echo "Бэкапы: $APP_DIR/backups"
