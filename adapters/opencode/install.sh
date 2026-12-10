#!/usr/bin/env bash
# Install the opencode build into ~/.config/opencode, backing up what it replaces. It fills in each
# role's model (OPENCODE_MODEL_STRONG / _STANDARD / _FAST, else the adapter's defaults), retires files
# this build no longer ships (moved into the backup, never deleted), writes team/installed.json and asks
# opencode whether it sees every role. It reads your opencode.json for per-role models and never writes it.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
DIST=$ROOT/dist/opencode
DEST=${OPENCODE_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/opencode}
BACKUPS=$DEST/backups

"$ROOT/tests/run.sh"

# Fill in the models first: an unsafe value stops the install before anything is copied.
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
python3 "$HERE/prepare.py" render --dist "$DIST" --out "$STAGE" --config "$DEST/opencode.json"

# A fresh dir per run, even for two runs in the same second.
mkdir -p "$BACKUPS"
BACKUP=$(mktemp -d "$BACKUPS/agentic-workflow-$(date +%Y%m%d-%H%M%S)-XXXXXX")

mkdir -p "$BACKUP/agents" "$DEST/agents" "$DEST/team/bin" "$DEST/team/docs" "$DEST/skills"
cp "$DEST"/agents/*.md "$BACKUP/agents/" 2>/dev/null || true
cp "$DEST/AGENTS.md" "$BACKUP/AGENTS.md" 2>/dev/null || true

# Remove each file first: a plain cp would write through a symlink at the destination.
rm -f "$DEST/AGENTS.md"
cp "$DIST/AGENTS.md" "$DEST/AGENTS.md"
for f in "$STAGE"/agents/*.md; do
  rm -f "$DEST/agents/$(basename "$f")"
  cp "$f" "$DEST/agents/"
done
install -m 0755 "$DIST"/bin/* "$DEST/team/bin/"
if [[ -d "$ROOT/docs" ]]; then cp "$ROOT"/docs/*.md "$DEST/team/docs/"; fi

# Back up what is there, remove it, and copy fresh: nothing is written through a symlink, and files
# of the user's never merge into ours. Returns 2 when the backup failed (nothing was removed).
install_skill() {
  mkdir -p "$BACKUP/skills" || return 2
  if [[ -L "$target" ]]; then
    cp -P "$target" "$BACKUP/skills/$name" || return 2
    rm "$target" || return 1
    echo "note: $target was a symlink; backed up the link and replaced it with a real directory."
  elif [[ -e "$target" ]]; then
    cp -RP "$target" "$BACKUP/skills/$name" || return 2
    rm -rf "$target" || return 1
  fi
  mkdir -p "$target" || return 1
  cp -R "$skill". "$target/" || return 1
}

for skill in "$DIST"/skills/*/; do
  name=$(basename "$skill")
  target="$DEST/skills/$name"
  rc=0
  install_skill || rc=$?
  if [[ $rc -ne 0 ]]; then
    if [[ $rc -eq 2 ]]; then
      echo "agentic-workflow install: skill $name failed: could not back up $target; nothing was removed" >&2
    else
      echo "agentic-workflow install: skill $name failed: could not replace $target (the original is backed up in $BACKUP)" >&2
    fi
    exit 1
  fi
done

"$ROOT/scripts/install-cleanup" --harness opencode --dest "$DEST" --skills "$DEST/skills" \
  --backup "$BACKUP" --dist "$DIST" --docs "$ROOT/docs"

python3 "$HERE/prepare.py" check --dest "$DEST" --dist "$DIST"

echo
echo "Installed AGENTS.md, agents, team tools and skills in $DEST. Backup: $BACKUP"
echo "Your opencode.json was not changed. The lead's model comes from your own opencode config."
