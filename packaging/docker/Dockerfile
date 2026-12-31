# Workroom Agent in a container: of your computer the agent has the folder you give it, and nothing else.
#
#   docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
#       the chats in this terminal
#   docker run -it --rm -v "${PWD}:/work" -v workroom:/data -p 127.0.0.1:8770:8770 ghcr.io/njprovk/workroom-agent serve
#       the window, in your browser
#
# Chats, settings and keys are in the volume workroom. On Linux add --network host (a model server at 127.0.0.1 is reached then, and
# no -p is needed) and --user "$(id -u):$(id -g)" (what the agent makes in the folder is yours). Podman needs -e WORKROOM_PUBLISHED=1 beside -p:
# from inside it cannot be seen there that a port is opened to this container alone.
#
# Built from the wheel:
#   python packaging/build_bundle.py wheel && docker build -t workroom-agent -f packaging/docker/Dockerfile .
FROM python:3.12-slim-trixie
LABEL org.opencontainers.image.title="Workroom Agent" \
      org.opencontainers.image.description="A workspace for AI agents on your own models, in a terminal or in your browser" \
      org.opencontainers.image.source="https://github.com/NjProVk/workroom-agent" \
      org.opencontainers.image.licenses="Apache-2.0"

# git, ssh, curl and ripgrep are for the agent; what else a project needs is put on top: FROM ghcr.io/njprovk/workroom-agent
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git libglib2.0-0t64 openssh-client procps ripgrep tini \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'

COPY dist/pypi/workroom-[0-9]*.whl packaging/docker/slim_qt.py /tmp/
# The internet for the agent comes with its packages; the browser and the screen have nothing to work on here.
RUN pip install --no-cache-dir --root-user-action=ignore /tmp/workroom-*.whl \
 && python /tmp/slim_qt.py \
 && python -m agent_sim.core.server_packages network \
 && rm /tmp/workroom-*.whl /tmp/slim_qt.py

COPY --chmod=755 packaging/docker/workroom-container /usr/local/bin/
ENV WORKROOM_CONTAINER=1 \
    WORKROOM_DATA_DIR=/data/app \
    AGENT_SIM_HOME=/data/engine \
    WORKROOM_UPGRADE="docker pull ghcr.io/njprovk/workroom-agent" \
    HOME=/data \
    PYTHONDONTWRITEBYTECODE=1
# Whoever the container runs as (--user) may write there.
RUN useradd --uid 1000 --home-dir /data workroom && mkdir -p /data /work && chmod 1777 /data /work
USER workroom
VOLUME /data
WORKDIR /work
EXPOSE 8770
ENTRYPOINT ["tini", "-g", "--", "workroom-container"]
