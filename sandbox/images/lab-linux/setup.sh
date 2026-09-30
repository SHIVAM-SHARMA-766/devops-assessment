#!/bin/bash
# Task: find the file containing "production-secret".
# Intended solution: grep -r production-secret / 2>/dev/null
set -euo pipefail

runuser -u candidate -- cp -a /etc/skel/. /home/candidate/ 2>/dev/null || true

mkdir -p /srv/app/releases/2026-09/config /srv/app/shared /srv/backups
cat > /srv/app/releases/2026-09/config/.env.bak <<INNER
DB_HOST=db.internal
DB_USER=app
# production-secret
APP_TOKEN=$EXAM_FLAG
INNER
chgrp ops /srv/app/releases/2026-09/config/.env.bak
chmod 0640 /srv/app/releases/2026-09/config/.env.bak

for i in 1 2 3; do
    printf 'APP_TOKEN=FLAG{decoy_not_the_real_one_%s}\n' "$i" > "/srv/app/shared/config_$i.env"
    printf 'nothing to see here\n' > "/srv/backups/dump_$i.sql"
done

runuser -u candidate -- tee /home/candidate/TASK.md >/dev/null <<'TASK'
# Task

Somewhere on this machine a file contains the string `production-secret`.
That same file holds your flag, on the APP_TOKEN line.

Find it and paste the flag into the answer box. It looks like FLAG{...}

Your flag is unique to you. Useful: grep, find, man.

Searching from / is fine, but skip the kernel's own directories or you will be
waiting a long time:

    grep -rl --exclude-dir=proc --exclude-dir=sys production-secret / 2>/dev/null
TASK
