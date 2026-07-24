FROM mcr.microsoft.com/devcontainers/base:bookworm

# Node.js (needed to install the Claude Code CLI, which ships as an npm package)
ARG NODE_MAJOR=22
RUN curl -fsSL https://deb.nodesource.com/setup_${NODE_MAJOR}.x | bash - \
    && apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code

# Pre-create the directories that get replaced by named volumes at runtime
# (see devcontainer.json), owned by the non-root `vscode` user. Docker seeds
# a new named volume from the image's content at that path, so this makes
# sure the volume starts out writable by vscode instead of root.
RUN mkdir -p /workspace/.venv /home/vscode/.cache/uv \
    && chown -R vscode:vscode /workspace /home/vscode/.cache

USER vscode

# uv manages the Python toolchain itself (it will fetch the Python version
# pinned in .python-version on first `uv sync`/`uv run`), so no system
# Python package is installed here.
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/home/vscode/.local/bin:${PATH}"
# The uv cache and .venv live on separate named volumes (different
# filesystems), so hardlinking package files between them isn't possible.
ENV UV_LINK_MODE=copy

WORKDIR /workspace
