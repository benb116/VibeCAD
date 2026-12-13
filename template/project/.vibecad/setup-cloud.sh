#!/usr/bin/env bash
# Setup script for Claude Code / Codex cloud environments: the same install path as a local machine.
# Paste into the environment's setup script field (Codex: the agent phase is offline, so install here).
# The KiCad step needs ppa.launchpadcontent.net and api.launchpad.net; without them the Python checks still run.
set -euo pipefail
exec "$(dirname "$0")/setup" --yes
