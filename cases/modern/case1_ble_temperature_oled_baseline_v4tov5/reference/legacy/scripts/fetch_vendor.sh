#!/bin/sh
set -eu

repo="vendor/X-CUBE-BLE1"
commit="d59ea46b0686519151d8d64df5b19233769fef2b"

if [ -e "$repo" ]; then
  echo "$repo already exists; inspect it before replacing it" >&2
  exit 2
fi
git clone --depth 1 --branch v6.2.2 \
  https://github.com/STMicroelectronics/x-cube-ble1.git "$repo"
actual=$(git -C "$repo" rev-parse HEAD)
if [ "$actual" != "$commit" ]; then
  echo "unexpected X-CUBE-BLE1 commit: $actual (wanted $commit)" >&2
  exit 1
fi
echo "$actual"
