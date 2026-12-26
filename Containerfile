# OMNIX OS. Based on the official Bazzite Deck image (Gaming Mode, AMD), always by digest: see locks/upstream.json.
FROM ghcr.io/ublue-os/bazzite-deck@sha256:21dd3c159f3ea0b0a146f968b7661f4b672ba9425218fddcb0d974e169d4afbd AS inputs
COPY locks /src/locks
COPY system_files/usr/lib/omnix/ox-01/usb-wake /src/usb-wake
COPY build_files/build-gpu-module.sh /src/
RUN bash /src/build-gpu-module.sh /src/locks /src/usb-wake

FROM scratch AS ctx
COPY build_files /build_files
COPY system_files /system_files
COPY assets /assets
COPY locks /locks
COPY LICENSE /
COPY docs /docs
COPY updates /updates
COPY --from=inputs /out /inputs

FROM ghcr.io/ublue-os/bazzite-deck@sha256:21dd3c159f3ea0b0a146f968b7661f4b672ba9425218fddcb0d974e169d4afbd
ARG OMNIX_VERSION=dev
ARG OMNIX_REVISION=unknown
LABEL org.opencontainers.image.title="OMNIX OS" org.opencontainers.image.description="Bazzite for the AMD BC-250, with the Omnix launcher"
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    OMNIX_VERSION="$OMNIX_VERSION" OMNIX_REVISION="$OMNIX_REVISION" bash /ctx/build_files/build.sh
RUN bootc container lint
