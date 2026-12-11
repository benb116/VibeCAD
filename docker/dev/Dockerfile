# Pinned dev image for VibeCAD projects: KiCad CLI plus the Python tooling. Used by CI, the
# devcontainer and anyone who wants the same builds locally.
# Build:  docker build -f docker/dev/Dockerfile -t ghcr.io/benb116/vibecad-dev:0.1.0 .
# The -full KiCad tag includes the 3D model library that board STEP exports and renders need.
FROM kicad/kicad:9.0.9-full

USER root
RUN apt-get update -q \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
      python3 python3-venv python3-pip git gcc make ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY template/project/tools/requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
ENV PATH="/opt/venv/bin:${PATH}" \
    MPLBACKEND=Agg

# As root the image has no global KiCad library tables, so ERC and DRC would report every
# standard library as missing. Use KiCad's defaults.
RUN cfg="$HOME/.config/kicad/9.0" && mkdir -p "$cfg" \
 && cp /usr/share/kicad/template/fp-lib-table /usr/share/kicad/template/sym-lib-table "$cfg/"

WORKDIR /work
