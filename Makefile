# Top-level targets for the chapter 15 case study.
#
#   make fetch      pinned artifacts of every case
#   make firmware   both boards, both variants (needs `python -m plaimera fetch` first)
#   make check      host model checks and the mutation check
#   make test       Plaimera tests, including the end-to-end migration
#   make demo       Plaimera demo run into runs/demo
#   make evaluate   Plaimera method evaluation into runs/eval
#   make clean      remove build outputs; preserve run archives

PYTHON ?= python3
CASE_SOURCE := $(CURDIR)/cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/source
VENDOR := $(CURDIR)/cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/artifacts
REFERENCE := $(CURDIR)/cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/reference

.PHONY: fetch all firmware check test demo evaluate clean

all: firmware check test

fetch:
	$(PYTHON) -m plaimera fetch --case cases/legacy/case1_ble_temperature_oled_baseline_v4tov5
	$(PYTHON) -m plaimera fetch --case cases/legacy/case3_modbus_freertos2zephyr
	$(PYTHON) -m plaimera fetch --case cases/legacy/case4_uart_f407towb55

firmware:
	$(MAKE) -C $(CASE_SOURCE)/f407_bluenrgms VENDOR=$(VENDOR)
	$(MAKE) -C $(CASE_SOURCE)/wb55_cubewb VENDOR=$(VENDOR)

check:
	$(MAKE) -C $(CASE_SOURCE)/host REFERENCE=$(REFERENCE) check
	cd $(CASE_SOURCE)/host && $(PYTHON) mutants.py
	$(PYTHON) cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/tools/check_original_behavior.py

test:
	PLAIMERA_SLOW=1 $(PYTHON) -m unittest discover -s tests -t . -v

demo:
	$(PYTHON) -m plaimera demo --workdir runs/demo

evaluate:
	$(PYTHON) -m plaimera evaluate --workdir runs/eval

clean:
	$(MAKE) -C $(CASE_SOURCE)/f407_bluenrgms VENDOR=$(VENDOR) clean
	$(MAKE) -C $(CASE_SOURCE)/wb55_cubewb VENDOR=$(VENDOR) clean
	$(MAKE) -C $(CASE_SOURCE)/host REFERENCE=$(REFERENCE) clean
