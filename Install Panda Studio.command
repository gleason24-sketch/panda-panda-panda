#!/bin/bash
# Double-click this file to set up Panda Studio on this Mac.
cd "$(dirname "$0")"
clear
echo "=== Setting up Panda Studio ==="
echo

# 1. Panda toolkit + Claude Code skill + Desktop launcher
./install.sh >/tmp/panda-install.log 2>&1 && echo "[ok] Panda toolkit installed" || { echo "[!!] Panda install hit a problem. Details: /tmp/panda-install.log"; }

# 2. 3D design libraries (used to build functional parts)
echo "... installing 3D design libraries (can take a few minutes)"
if python3 -m pip install --user -q -r requirements-cad.txt >/tmp/panda-cad.log 2>&1 \
   || python3 -m pip install --user --break-system-packages -q -r requirements-cad.txt >>/tmp/panda-cad.log 2>&1; then
  echo "[ok] 3D design libraries installed"
else
  echo "[!!] 3D design libraries did not install. Details: /tmp/panda-cad.log"
fi

# 3. Printer connection tool (reads printer status and loaded filament)
export PATH="$HOME/.local/bin:$HOME/.claude/local:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v bambu-pp-cli >/dev/null 2>&1; then
  if command -v npx >/dev/null 2>&1; then
    echo "... installing the printer connection tool"
    npx -y @mvanhorn/printing-press-library install bambu --cli-only >/tmp/panda-bambu.log 2>&1 \
      && echo "[ok] Printer connection tool installed" \
      || echo "[!!] Printer connection tool did not install. Details: /tmp/panda-bambu.log"
  else
    echo "[!!] Node.js is missing, so the printer connection tool was skipped."
  fi
else
  echo "[ok] Printer connection tool already installed"
fi

# 4. Printer serial + access code (typed by you, saved only on this Mac)
ENV_FILE="$HOME/.panda-panda-panda/printer.env"
if [ ! -f "$ENV_FILE" ]; then
  echo
  echo "Now connect your printer. On the P1S screen open Settings, then the network (WLAN) page."
  echo "You'll see the Access Code there. The serial number is under Settings > Device."
  read -r -p "Printer serial number: " SERIAL
  read -r -s -p "Printer access code (hidden as you type): " CODE; echo
  umask 077
  printf 'export BAMBU_SERIAL=%q\nexport BAMBU_ACCESS_CODE=%q\nexport PANDA_PRINTER=p1s\n' "$SERIAL" "$CODE" > "$ENV_FILE"
  echo "[ok] Printer details saved on this Mac"
else
  echo "[ok] Printer details already saved"
fi

# 5. Checks
echo
command -v claude >/dev/null 2>&1 || [ -x "$HOME/.local/bin/claude" ] && echo "[ok] Claude Code found" || echo "[!!] Claude Code not found. Install it from https://docs.claude.com/en/docs/claude-code/setup and sign in."
[ -d "/Applications/BambuStudio.app" ] && echo "[ok] Bambu Studio found" || echo "[!!] Bambu Studio not found. Install it from https://bambulab.com/en/download/studio"
source "$ENV_FILE"
python3 "$HOME/.panda-panda-panda/scripts/bambu_preflight.py" status >/tmp/panda-status.log 2>&1 \
  && echo "[ok] Talked to your printer" \
  || echo "[!!] Couldn't reach the printer yet. Details: /tmp/panda-status.log"

echo
echo "=== Done. Opening Panda Studio... ==="
echo "(Next time, just double-click 'Panda Studio' on your Desktop.)"
exec "$HOME/.panda-panda-panda/Panda Studio.command"
