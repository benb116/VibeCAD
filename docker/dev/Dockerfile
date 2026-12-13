# Pinned dev image for VibeCAD projects: KiCad CLI plus the Python tooling. Used by CI, the
# devcontainer and anyone who wants the same builds locally.
# Build:  docker build -f docker/dev/Dockerfile -t ghcr.io/benb116/vibecad-dev:0.2.0 .
# The -full KiCad tag includes the 3D model library that board STEP exports and renders need.
FROM kicad/kicad:10.0.9-full

USER root
RUN apt-get update -q \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
      python3 python3-venv python3-pip git build-essential ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The base image's Python may be older than the tooling needs (3.12+), so uv provisions it.
COPY template/project/.vibecad/requirements.txt template/project/.vibecad/requirements-nodeps.txt template/project/.vibecad/requirements-firmware.txt /tmp/
RUN python3 -m venv /opt/uv && /opt/uv/bin/pip install --no-cache-dir uv==0.13.14 \
 && /opt/uv/bin/uv venv --python 3.12 /opt/venv \
 && /opt/uv/bin/uv pip install --python /opt/venv/bin/python -r /tmp/requirements.txt \
 && /opt/uv/bin/uv pip install --python /opt/venv/bin/python -r /tmp/requirements-firmware.txt \
 && /opt/uv/bin/uv pip install --python /opt/venv/bin/python --no-deps -r /tmp/requirements-nodeps.txt
ENV PATH="/opt/venv/bin:${PATH}" \
    MPLBACKEND=Agg

# As root the image has no global KiCad library tables, so ERC and DRC would report every
# standard library as missing. Use KiCad's defaults.
RUN cfg="$HOME/.config/kicad/10.0" && mkdir -p "$cfg" \
 && cp /usr/share/kicad/template/fp-lib-table /usr/share/kicad/template/sym-lib-table "$cfg/"

WORKDIR /work
