#!/usr/bin/env bash
# READ-ONLY inspection; never stop/start/restart or modify a service.
set -u
echo "=== 6A23 FIELD PREFLIGHT (READ ONLY) ==="
printf 'UTC: '; date -u '+%Y-%m-%dT%H:%M:%SZ' || true
printf 'Host: '; hostname || true
printf 'Architecture: '; uname -m || true
printf 'Kernel: '; uname -r || true
if [ -r /etc/os-release ]; then
    grep -E '^(ID|VERSION_ID|PRETTY_NAME)=' /etc/os-release || true
fi
echo '=== INSTALLED TOOLS ==='
for name in python3.8 python3 pip3 ffmpeg nginx sha256sum unzip; do
    if command -v "$name" >/dev/null 2>&1; then
        printf '%s: %s\n' "$name" "$(command -v "$name")"
    else
        printf '%s: not on PATH\n' "$name"
    fi
done
python3.8 --version 2>&1 || true
python3 --version 2>&1 || true
echo '=== SERVICE (NO CONTROL ACTION) ==='
if command -v systemctl >/dev/null 2>&1; then
    systemctl is-active plns_cru.service 2>/dev/null || true
    systemctl show plns_cru.service --no-pager \
        -p User -p WorkingDirectory -p ExecStart 2>/dev/null || true
fi
echo '=== COMMON DEPLOY PATHS ==='
# The actual site uses /home/user/web/plns_cru (Python source) and
# /var/www/plns_cru (nginx frontend). Keep the alternate layouts as probes.
for p in /home/user/web/plns_cru/PlnsCru.py \
    /home/user/web/plns_cru/Config.yaml \
    /home/user/web/zlmediakitArm/config.ini \
    /var/www/plns_cru/index.html \
    /home/nvidia/web/plns_cru/PlnsCru.py \
    /home/nvidia/web/_internal/Config.yaml \
    /home/nvidia/web/web_plns/index.html; do
    if [ -e "$p" ]; then echo "present: $p"; else echo "absent: $p"; fi
done
echo '=== FREE SPACE ==='
df -h . 2>/dev/null || true
echo '=== END; NO CHANGES MADE ==='
