FROM python:3.11-slim-bullseye@sha256:9e25f400253a5fa3191813d6a67eb801ca1e6f012b3bd2588fa6920b59e3eba6 AS package
WORKDIR /build

RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list && \
    apt-get update && apt-get install -y --no-install-recommends binutils && \
    rm -rf /var/lib/apt/lists/*
COPY requirements-build.txt .
RUN python -m pip install --no-cache-dir -r requirements-build.txt

COPY main.py .
COPY src ./src
RUN python -m PyInstaller --noconfirm --onedir --name SandBox-Games --paths src \
    --collect-submodules games --collect-submodules core \
    --add-data 'src/games/quadrant_game/configs:games/quadrant_game/configs' \
    --distpath /release main.py

FROM python:3.11-slim-bullseye@sha256:9e25f400253a5fa3191813d6a67eb801ca1e6f012b3bd2588fa6920b59e3eba6 AS build
COPY --from=package /release/ /release/
