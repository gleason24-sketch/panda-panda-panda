#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PPP_HOME="${PPP_HOME:-$HOME/.panda-panda-panda}"

echo "Installing Panda Panda Panda runtime to $PPP_HOME ..."
mkdir -p "$PPP_HOME/scripts" "$PPP_HOME/data" "$PPP_HOME/runs" "$PPP_HOME/cad_lib"

cp "$REPO_ROOT/scripts/"*.py "$PPP_HOME/scripts/"
chmod +x "$PPP_HOME/scripts/"*.py
cp "$REPO_ROOT/cad_lib/"*.py "$PPP_HOME/cad_lib/"
cp "$REPO_ROOT/data/"bambu_*_project_settings_template.json "$PPP_HOME/data/"
cp "$REPO_ROOT/data/BambuStudio-LICENSE.txt" "$REPO_ROOT/data/BambuStudio-NOTICE.md" "$PPP_HOME/data/"

# Install agent skill for Claude Code
CLAUDE_SKILLS_DIR="${HOME}/.claude/skills"
mkdir -p "$CLAUDE_SKILLS_DIR/panda-panda-panda/references"
cp "$REPO_ROOT/skills/panda-panda-panda/SKILL.md" "$CLAUDE_SKILLS_DIR/panda-panda-panda/"
cp "$REPO_ROOT/skills/panda-panda-panda/references/"*.md "$CLAUDE_SKILLS_DIR/panda-panda-panda/references/"
echo "Installed Claude Code skill: $CLAUDE_SKILLS_DIR/panda-panda-panda"

# Install agent skill for Codex if ~/.codex exists
if [ -d "${HOME}/.codex" ]; then
  CODEX_SKILLS_DIR="${HOME}/.codex/skills"
  mkdir -p "$CODEX_SKILLS_DIR/panda-panda-panda/references"
  cp "$REPO_ROOT/skills/panda-panda-panda/SKILL.md" "$CODEX_SKILLS_DIR/panda-panda-panda/"
  cp "$REPO_ROOT/skills/panda-panda-panda/references/"*.md "$CODEX_SKILLS_DIR/panda-panda-panda/references/"
  echo "Installed Codex skill: $CODEX_SKILLS_DIR/panda-panda-panda"
fi

# Panda Studio launcher (double-click on macOS)
LAUNCHER="$PPP_HOME/Panda Studio.command"
cat > "$LAUNCHER" <<'LAUNCH'
#!/bin/bash
cd "$HOME"
export PATH="$HOME/.local/bin:$HOME/.claude/local:/opt/homebrew/bin:/usr/local/bin:$PATH"
[ -f "$HOME/.panda-panda-panda/printer.env" ] && source "$HOME/.panda-panda-panda/printer.env"
exec python3 "$HOME/.panda-panda-panda/scripts/panda_studio.py" "$@"
LAUNCH
chmod +x "$LAUNCHER"
if [ -d "$HOME/Desktop" ]; then
  cp "$LAUNCHER" "$HOME/Desktop/Panda Studio.command"
  echo "Added Panda Studio to your Desktop (double-click to open)."
fi

echo ""
echo "Running environment doctor..."
python3 "$PPP_HOME/scripts/bambu_preflight.py" doctor || true
