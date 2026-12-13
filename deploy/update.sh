#!/usr/bin/env bash
# Update the demo on the server:  bash /var/www/ritter-demo/deploy/update.sh
# Tests run first; if they fail, the running demo is left as it was.
set -euo pipefail
cd /var/www/ritter-demo
git pull --ff-only
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -m pytest -q -p no:cacheprovider
systemctl restart ritter-demo
# the voice agent reads its words and prices from the code: send it the new ones (skipped when voice is not set up)
grep -q '^RETELL_API_KEY=.' .env && sudo -u www-data .venv/bin/python -m app.voice || true
sleep 3
curl -fsS http://127.0.0.1:8410/health && echo " - running"
