#!/usr/bin/env bash
# Lance RoxyCraft. Installe uv (gestionnaire Python) au premier lancement si besoin.
set -e
cd "$(dirname "$0")"
if ! command -v uv >/dev/null 2>&1; then
  echo "Installation de uv (une seule fois)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
exec uv run --quiet roxycraft "$@"
