# External vendor packages

This project is pinned to X-CUBE-BLE1 v6.2.2 at commit
`d59ea46b0686519151d8d64df5b19233769fef2b`. The six BlueNRG-MS sources used
by the Makefile are deliberately not replaced by an L476 board project or by
another middleware release.

Fetch the package when network access is available:

```sh
git clone --depth 1 --branch v6.2.2 \
  https://github.com/STMicroelectronics/x-cube-ble1.git vendor/X-CUBE-BLE1
test "$(git -C vendor/X-CUBE-BLE1 rev-parse HEAD)" = \
  d59ea46b0686519151d8d64df5b19233769fef2b
```

CubeMX supplies the STM32CubeF4 HAL and CMSIS device headers. Keep the HAL
release selected by the generated `.ioc` together with the project backup and
record its exact version in the build notes. The current execution environment
could not resolve `github.com`, so the vendor checkout and ARM build must be
completed on a networked STM32CubeIDE host.
