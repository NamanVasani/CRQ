#!/bin/sh
# Nightly reset of the PUBLIC demo (S9-T3): throw the demo database away and make it again from the
# fictional data. Run by cron on the demo server, e.g. every night at 03:30 server time:
#   30 3 * * * /home/ubuntu/CRQ/deploy/demo/reset-demo.sh >> /home/ubuntu/crq-demo-reset.log 2>&1
# Safe by design: inside the container `python -m app.demo.reset` refuses to run unless DATA_MODE=demo.
set -eu
cd "$(dirname "$0")"
echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') demo reset: start"
docker compose --env-file demo.env stop crq
docker compose --env-file demo.env run --rm --no-deps crq python -m app.demo.reset
docker compose --env-file demo.env start crq
echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') demo reset: done"
