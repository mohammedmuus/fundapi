#!/usr/bin/env bash
# Deploy a branch (default main) to this server.
# Run as the deploy user: /srv/fundapi/app/deploy/deploy.sh
set -euo pipefail

APP_DIR=/srv/fundapi/app
VENV=/srv/fundapi/venv
ENV_FILE=/etc/fundapi/fundapi.env
BRANCH=${1:-main}

# Run a manage.py command as the fundapi user, with the server settings loaded.
manage() {
    sudo -u fundapi bash -c "set -a; source '$ENV_FILE'; set +a; cd '$APP_DIR' && '$VENV/bin/python' manage.py $*"
}

cd "$APP_DIR"

echo "==> Fetching $BRANCH"
git fetch --prune origin
git checkout "$BRANCH"
git reset --hard "origin/$BRANCH"
git rev-parse --short HEAD > RELEASE

echo "==> Installing dependencies"
"$VENV/bin/pip" install --quiet -r requirements.txt

echo "==> Checking settings"
manage check --deploy --fail-level ERROR

echo "==> Applying migrations"
manage migrate --noinput
manage create_audit_partitions

echo "==> Collecting static files"
SECRET_KEY=build-only-not-used-at-runtime "$VENV/bin/python" manage.py collectstatic --noinput --verbosity 0

echo "==> Reloading Gunicorn"
sudo systemctl reload fundapi

echo "==> Waiting for the app"
for _ in $(seq 1 10); do
    if curl -fsS http://127.0.0.1:8000/ready/ > /dev/null; then
        echo "==> Deployed $(git rev-parse --short HEAD)"
        exit 0
    fi
    sleep 2
done

echo "!! App did not become ready. Check: journalctl -u fundapi -n 50" >&2
exit 1
