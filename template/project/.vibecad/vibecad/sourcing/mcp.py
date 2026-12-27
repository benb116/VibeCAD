"""Supplier MCP servers chosen by `sourcing.mcp` in project.toml; `agents/files.py` writes them to `.mcp.json`, `.codex/config.toml` and `.gemini/settings.json`.

Servers are community projects, not ours: check each one's README before trusting it with keys. Secrets are
never written to the file; it references ${ENV_VARS} (Claude Code and Gemini CLI expand them) or names the variables to forward (Codex `env_vars`).
"""
from __future__ import annotations


# name -> (server config, what it covers, env vars it can use)
SERVERS: dict[str, dict] = {
    "pcbparts": {
        "covers": "JLCPCB/LCSC parametric search, stock, price, alternates, KiCad symbols; DigiKey and Mouser lookups on a shared quota",
        "url": "https://github.com/Averyy/pcbparts-mcp",
        "config": {"type": "http", "url": "https://pcbparts.dev/mcp"},
        "env": [],
    },
    "partuno": {
        "covers": "DigiKey and Mouser search, offers, BOM analysis with your own API keys",
        "url": "https://github.com/JPMarhefka/partuno",
        "config": {"command": "uvx", "args": ["--from", "partuno", "partuno-mcp"],
                   "env": {k: "${%s}" % k for k in ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET", "MOUSER_API_KEY")}},
        "env": ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET", "MOUSER_API_KEY"],
    },
    "nexar": {
        "covers": "Octopart (all distributors) via Nexar",
        "url": "https://github.com/LukeL99/nexar-mcp",
        "config": {"command": "npx", "args": ["-y", "nexar-mcp"],
                   "env": {k: "${%s}" % k for k in ("NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET")}},
        "env": ["NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"],
    },
}


def render(names: list[str]) -> dict:
    unknown = [n for n in names if n not in SERVERS]
    if unknown:
        raise SystemExit(f"unknown MCP server {unknown}; known: {', '.join(SERVERS)}")
    return {"mcpServers": {n: SERVERS[n]["config"] for n in names}}
