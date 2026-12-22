# STM32CubeF4 HAL placeholder

CubeMX normally copies `Drivers/CMSIS` and `Drivers/STM32F4xx_HAL_Driver`
from the selected STM32CubeF4 package into this project. The execution
environment did not provide that package, so the directories are kept as
project anchors and the Makefile uses them when the package is installed.

Do not mix HAL headers or sources from another STM32 family or another release.
