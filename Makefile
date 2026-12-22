# Top-level targets for the chapter 15 case study.
#
#   make fetch      pinned artifacts of every case
#   make firmware   both boards, both variants (needs `python -m plaimera fetch` first)
#   make check      host model checks and the mutation check
#   make test       Plaimera tests, including the end-to-end migration
#   make demo       Plaimera demo run into runs/demo
#   make evaluate   Plaimera method evaluation into runs/eval
#   make figures    regenerate docs/figures/*.drawio
#   make clean      remove build outputs; preserve run archives

PYTHON ?= python3
CASE_SOURCE := $(CURDIR)/cases/ble_temperature/source
VENDOR := $(CURDIR)/cases/ble_temperature/artifacts
REFERENCE := $(CURDIR)/cases/ble_temperature/reference

.PHONY: fetch all firmware check test demo evaluate figures clean

all: firmware check test

fetch:
	$(PYTHON) -m plaimera fetch --case cases/ble_temperature
	$(PYTHON) -m plaimera fetch --case cases/modbus_rtu

firmware:
	$(MAKE) -C $(CASE_SOURCE)/f407_bluenrgms VENDOR=$(VENDOR)
	$(MAKE) -C $(CASE_SOURCE)/wb55_cubewb VENDOR=$(VENDOR)

check:
	$(MAKE) -C $(CASE_SOURCE)/host REFERENCE=$(REFERENCE) check
	cd $(CASE_SOURCE)/host && $(PYTHON) mutants.py
	$(PYTHON) cases/ble_temperature/tools/check_original_behavior.py

test:
	PLAIMERA_SLOW=1 $(PYTHON) -m unittest discover -s tests -t . -v

demo:
	$(PYTHON) -m plaimera demo --workdir runs/demo

evaluate:
	$(PYTHON) -m plaimera evaluate --workdir runs/eval

figures:
	$(PYTHON) docs/figures/make_figures.py

clean:
	$(MAKE) -C $(CASE_SOURCE)/f407_bluenrgms VENDOR=$(VENDOR) clean
	$(MAKE) -C $(CASE_SOURCE)/wb55_cubewb VENDOR=$(VENDOR) clean
	$(MAKE) -C $(CASE_SOURCE)/host REFERENCE=$(REFERENCE) clean
