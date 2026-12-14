#!/usr/bin/env bash
# Create .env from .env.example with a freshly generated POSTGRES_PASSWORD.
# Never overwrites an existing .env and never prints the password.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -e .env ]; then
  echo ".env already exists; leaving it unchanged." >&2
  exit 0
fi

umask 077
password="$(openssl rand -hex 24)"
sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=${password}/" .env.example > .env
chmod 600 .env
echo "Created .env (mode 600) with a generated POSTGRES_PASSWORD."
