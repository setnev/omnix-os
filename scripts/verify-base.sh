#!/usr/bin/env bash
# Check upstream's signature on the locked base image, and that the Containerfile uses exactly that image.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
image="$(jq -r '.image+"@"+.digest' locks/upstream.json)"; key="${1:-locks/ublue-os.pub}"
[[ "$(grep -cE "^FROM $image( AS inputs)?\$" Containerfile)" == 2 ]] || { echo "Containerfile and locks/upstream.json differ" >&2; exit 1; }
[[ "$key" != locks/ublue-os.pub ]] || echo "$(jq -r .signature.key_sha256 locks/upstream.json)  $key" | sha256sum -c --quiet
cosign=(podman run --rm --network=host -v "$(realpath "$key"):/key.pub:ro,Z" ghcr.io/sigstore/cosign/cosign:v3.1.5)
"${cosign[@]}" verify --new-bundle-format=false --key /key.pub "$image" >/dev/null 2>&1 || { echo "NOT SIGNED by $key: $image" >&2; exit 1; }
echo "signed by upstream: $image"
