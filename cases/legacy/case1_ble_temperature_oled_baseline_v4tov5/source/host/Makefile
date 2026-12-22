CC ?= cc
REFERENCE ?= ../../reference
SAN ?= -fsanitize=address,undefined -fno-omit-frame-pointer
CFLAGS := -std=c11 -O1 -g -Wall -Wextra -Werror -Wpedantic $(SAN)
COMMON := ../common/temperature_contract.c ../common/temperature_app.c ../common/tsvc.c
HDR := $(wildcard ../common/*.h *.h stubs/*/*.h ../wb55_cubewb/App/*.h)
BNRG_INC := -Istubs/bnrg -I../common -I. -I../f407_bluenrgms/Core/Inc
WB_INC := -Istubs/wb -I../common -I. -I../wb55_cubewb/App
BNRG_SRC := $(COMMON) ../f407_bluenrgms/Core/Src/port_bluenrgms.c fake_stack.c bnrg_fake.c sim_board.c harness.c
WB_SRC := $(COMMON) ../wb55_cubewb/App/custom_stm.c ../wb55_cubewb/App/custom_app.c fake_stack.c wb_fake.c sim_board.c harness.c
PROGRAMS := build/test_core build/harness_bnrg_fixture build/harness_bnrg_live build/harness_wb_fixture build/harness_wb_live build/probe_wb build/harness_original_fixture
.PHONY: all check clean
all: $(PROGRAMS)
build:
	mkdir -p $@
build/test_core: test_core.c sim_board.c $(COMMON) ../common/tmp125.c $(HDR) | build
	$(CC) $(CFLAGS) -I../common -I. $(filter %.c,$^) -o $@
build/harness_bnrg_fixture: $(BNRG_SRC) $(HDR) | build
	$(CC) $(CFLAGS) -DBINDING_BNRG $(BNRG_INC) $(filter %.c,$^) -o $@
build/harness_bnrg_live: $(BNRG_SRC) $(HDR) | build
	$(CC) $(CFLAGS) -DBINDING_BNRG -DTEMP_VARIANT_LIVE $(BNRG_INC) $(filter %.c,$^) -o $@
build/harness_wb_fixture: $(WB_SRC) $(HDR) | build
	$(CC) $(CFLAGS) -DBINDING_WB $(WB_INC) $(filter %.c,$^) -o $@
build/harness_wb_live: $(WB_SRC) $(HDR) | build
	$(CC) $(CFLAGS) -DBINDING_WB -DTEMP_VARIANT_LIVE $(WB_INC) $(filter %.c,$^) -o $@
build/harness_original_fixture: harness.c original_sensor.c fake_stack.c bnrg_fake.c sim_board.c ../common/temperature_contract.c $(REFERENCE)/legacy/Core/Src/ble_temperature.c $(HDR) | build
	$(CC) $(CFLAGS) -DBINDING_BNRG -DSOURCE_ORIGINAL -include $(REFERENCE)/legacy/Core/Inc/tmp125.h $(BNRG_INC) -I$(REFERENCE)/legacy/Core/Inc $(filter %.c,$^) -o $@
build/probe_wb: probe_wb.c fake_stack.c wb_fake.c ../common/temperature_contract.c $(HDR) | build
	$(CC) $(CFLAGS) $(WB_INC) $(filter %.c,$^) -o $@
check: all
	@mkdir -p build/evidence
	ASAN_OPTIONS=detect_leaks=0 build/test_core
	@set -e; for b in bnrg wb; do for s in stream refusal advretry fault rapid wrap uptime startup; do ASAN_OPTIONS=detect_leaks=0 build/harness_$${b}_fixture --scenario $$s --trace build/evidence/$$s-$$b.trace.jsonl --cmdlog build/evidence/$$s-$$b.cmd.jsonl; done; done
	ASAN_OPTIONS=detect_leaks=0 build/probe_wb --out build/evidence/probe-wb.cmd.jsonl
clean:
	rm -rf build
