#!/usr/bin/env bash
# Setup script for Claude Code cloud sessions: installs the same pinned tools as the dev image, so
# Claude can run `tools/build` remotely. Paste into the environment's setup script field.
# Needs network access to ppa.launchpadcontent.net / api.launchpad.net (KiCad PPA) and PyPI.
# If those hosts are blocked, KiCad steps are unavailable; the Python checks still run.
set -euo pipefail
KICAD_SERIES=9.0
export DEBIAN_FRONTEND=noninteractive
if ! command -v kicad-cli >/dev/null; then
  apt-get update -q
  apt-get install -y -q software-properties-common
  if add-apt-repository -y "ppa:kicad/kicad-${KICAD_SERIES}-releases"; then
    apt-get update -q && apt-get install -y -q kicad
  else
    echo "WARNING: KiCad PPA unreachable; electrical builds will not run here." >&2
  fi
fi
python3 -m pip install -q -r "$(dirname "$0")/../tools/requirements.txt"
python3 -m pip install -q --no-deps -r "$(dirname "$0")/../tools/requirements-nodeps.txt"
