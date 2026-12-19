# Fully qualified, so engines without short-name resolution (Podman) build it as Docker does
FROM docker.io/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

# >>> tool layer: install the wrapped workflow, pinned (filled in per workflow)
# Cellpose 4.2.1.1 in its own venv (/opt/cellpose), every package pinned: requirements-tool.txt is the
# pip freeze of a working environment (torch with CUDA 12.6, which runs on the CPU when there is no GPU;
# dinov3 at a commit, for the cpdino models).
COPY requirements-tool.txt /opt/requirements-tool.txt
RUN python -m venv /opt/cellpose \
    && /opt/cellpose/bin/pip install --extra-index-url https://download.pytorch.org/whl/cu126 -r /opt/requirements-tool.txt \
    && chmod -R a+rX /opt/cellpose
# The built-in models, from the HuggingFace repository Cellpose downloads them from, at a fixed revision
# and checked against their sha256: in the image, as the job has no network.
ENV CELLPOSE_LOCAL_MODELS_PATH=/opt/cellpose-models
ARG CELLPOSE_MODELS_REVISION=7c61431b5fbb078f3296754bd15d9f51b320f837
COPY cellpose-models.sha256 /opt/cellpose-models.sha256
RUN mkdir -p "$CELLPOSE_LOCAL_MODELS_PATH" && cd "$CELLPOSE_LOCAL_MODELS_PATH" \
    && for model in cpsam_v2 cpsam cpdino cpdino-vitb; do \
         python -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" \
           "https://huggingface.co/mouseland/cellpose-sam/resolve/${CELLPOSE_MODELS_REVISION}/${model}" "$model"; \
       done \
    && sha256sum -c /opt/cellpose-models.sha256 \
    && chmod -R a+rX "$CELLPOSE_LOCAL_MODELS_PATH"
# <<< tool layer

# --- bilayers layer: spec parsing, OME-Zarr conversion, RO-Crate ---
RUN pip install "bilayers-auto-container @ git+https://github.com/NL-BioImaging/bilayers-auto-container.git@v0.3.0"

LABEL org.opencontainers.image.title="bilayers_Cellpose" \
      org.opencontainers.image.description="bilayers workflow container for Cellpose, generated using bilayers-auto-container (https://github.com/NL-BioImaging/bilayers-auto-container)" \
      org.opencontainers.image.source="https://github.com/Cellular-Imaging-Amsterdam-UMC/bilayers_Cellpose" \
      org.opencontainers.image.licenses="BSD-3-Clause"

# folder (in the build context) holding this workflow's config.yaml
ARG WORKFLOW_DIR=.
COPY ${WORKFLOW_DIR}/config.yaml wrapper.py /app/
RUN mkdir -p /data/in /data/out
WORKDIR /app
ENTRYPOINT ["python", "/app/wrapper.py"]
