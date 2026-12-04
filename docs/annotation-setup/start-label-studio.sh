#!/usr/bin/env bash
# Start Label Studio for annotation (spec 006, FR-11; docs/annotation-setup.md).
#
# Usage: docs/annotation-setup/start-label-studio.sh <annotator-name> [port]
# The port defaults to 8080; give another to run two copies side by side.
#
# Always start Label Studio with this script. It sets, before Label Studio loads:
# - its data folder under the gitignored data/work/label-studio/<annotator>/;
# - usage analytics off, error reports (Sentry) off and the PyPI version check off;
# - the server bound to 127.0.0.1 only, without opening a browser.
# Label Studio 1.23.2 with sentry-sdk 3.x crashes at startup unless Sentry is off, which is
# one more reason never to run `label-studio` directly. `label-studio --version` also starts
# the server, so the version is checked here with `uv tool list` instead.
set -euo pipefail

PINNED="1.23.2"
annotator="${1:-}"
port="${2:-8080}"
if [[ ! "$annotator" =~ ^[a-z][a-z0-9-]*$ ]]; then
  echo "Usage: $0 <annotator-name> (lowercase letters, digits and hyphens)" >&2
  exit 2
fi
if [[ ! "$port" =~ ^[0-9]{4,5}$ ]]; then
  echo "Port must be a number such as 8081." >&2
  exit 2
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
installed="$(uv tool list 2>/dev/null | awk '$1 == "label-studio" {print $2}')"
if [[ "$installed" != "v$PINNED" ]]; then
  echo "Label Studio $PINNED isn't installed (found: ${installed:-none})." >&2
  echo "Run: uv tool install label-studio==$PINNED" >&2
  exit 1
fi

export LABEL_STUDIO_BASE_DATA_DIR="$repo/data/work/label-studio/$annotator"
export COLLECT_ANALYTICS=false
export SENTRY_DSN=
export FRONTEND_SENTRY_DSN=
export LATEST_VERSION_CHECK=false
mkdir -p "$LABEL_STUDIO_BASE_DATA_DIR"

echo "Label Studio $PINNED for '$annotator'"
echo "  data:    data/work/label-studio/$annotator (gitignored)"
echo "  address: http://127.0.0.1:$port (this machine only)"
echo "The first start sets up the database and can take several minutes. Stop with Ctrl+C."
exec label-studio start --internal-host 127.0.0.1 --port "$port" --no-browser
