#!/bin/sh
set -e

# Apply migrations before starting the app (convenience for local/dev;
# in real prod this is a separate deploy step).
alembic upgrade head

exec "$@"
