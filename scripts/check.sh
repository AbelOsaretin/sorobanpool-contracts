#!/usr/bin/env bash
set -euo pipefail

# scripts/check.sh: Local pre-commit script mirroring CI checks.
# Runs fmt check, clippy with -D warnings, workspace tests (pinned toolchain), typos and the markdown link check.
# Fails fast: the first failing step stops the run (set -e), cheapest checks first.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

if [[ "${1:-}" == "--install-hook" ]]; then
  HOOK_DEST="$ROOT_DIR/.git/hooks/pre-commit"
  mkdir -p "$ROOT_DIR/.git/hooks"
  cat <<'EOF' > "$HOOK_DEST"
#!/usr/bin/env bash
exec ./scripts/check.sh
EOF
  chmod +x "$HOOK_DEST"
  echo "✓ Pre-commit hook installed at .git/hooks/pre-commit"
  exit 0
fi

# Detect pinned toolchain channel from rust-toolchain.toml
TOOLCHAIN_ARG=""
if [[ -f "rust-toolchain.toml" ]]; then
  CHANNEL=$(grep -E '^\s*channel\s*=' rust-toolchain.toml | sed -E 's/.*"([^"]+)".*/\1/')
  if [[ -n "$CHANNEL" ]] && rustup toolchain list 2>/dev/null | grep -q "$CHANNEL"; then
    TOOLCHAIN_ARG="+$CHANNEL"
  fi
fi

if ! command -v typos >/dev/null 2>&1; then
  echo "error: 'typos' is not installed (CI runs it). Install with: cargo install typos-cli --locked" >&2
  exit 1
fi

echo "==> Running cargo fmt check..."
cargo ${TOOLCHAIN_ARG} fmt --all -- --check

echo "==> Running cargo clippy..."
cargo ${TOOLCHAIN_ARG} clippy --workspace --all-targets -- -D warnings

echo "==> Running typos..."
typos

echo "==> Checking markdown links..."
python3 scripts/check_markdown_links.py

echo "==> Running cargo test..."
cargo ${TOOLCHAIN_ARG} test --workspace

echo "✓ All checks passed!"
