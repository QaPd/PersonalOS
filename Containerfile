# PeanutOS
#
# Which Bazzite to build on. The GitHub build sets this for each PeanutOS version:
#   peanutos-nvidia -> ghcr.io/ublue-os/bazzite-nvidia-open:stable (NVIDIA RTX PCs)
#   peanutos        -> ghcr.io/ublue-os/bazzite:stable             (AMD/Intel PCs and VMs)
ARG BASE_IMAGE=ghcr.io/ublue-os/bazzite-nvidia-open:stable

# Build scripts and PeanutOS files, kept out of the final image
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files

FROM ${BASE_IMAGE}

# Set by the build so PeanutOS knows its own name (Bazzite's tools read it)
ARG IMAGE_NAME=peanutos-nvidia
ARG IMAGE_VENDOR=qapd

### MODIFICATIONS
## Everything PeanutOS changes lives in build_files/ (scripts) and system_files/ (files).
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    IMAGE_NAME="${IMAGE_NAME}" IMAGE_VENDOR="${IMAGE_VENDOR}" /ctx/build.sh

### LINTING
## Verify final image and contents are correct.
RUN bootc container lint
