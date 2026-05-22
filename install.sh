#!/usr/bin/env sh
set -eu

PROJECT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "python3 is required. Install it with: pkg install python" >&2
  exit 1
fi

chmod +x "$PROJECT_DIR/bin/ttop"
mkdir -p "$PROJECT_DIR/logs"

if [ -n "${PREFIX:-}" ] && [ -d "$PREFIX/bin" ] && [ -w "$PREFIX/bin" ]; then
  TARGET="$PREFIX/bin/ttop"
elif [ -d "$HOME/.local/bin" ] || mkdir -p "$HOME/.local/bin"; then
  TARGET="$HOME/.local/bin/ttop"
else
  echo "Could not find a writable launcher directory." >&2
  exit 1
fi

cat > "$TARGET" <<EOF
#!/usr/bin/env sh
cd "$PROJECT_DIR"
exec "$PYTHON_BIN" -B -m ttop "\$@"
EOF
chmod +x "$TARGET"

echo "Installed ttop launcher at $TARGET"
echo "Run: ttop"
