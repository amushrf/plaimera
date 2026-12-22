CC ?= gcc
CFLAGS ?= -std=c11 -Wall -Wextra -Werror -O2
CPPFLAGS += -I../host_stubs -I../../Core/Inc

.PHONY: all clean
all: test_tmp125

test_tmp125: test_tmp125.c ../../Core/Src/tmp125.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $^ -o $@
	./$@

clean:
	rm -f test_tmp125
