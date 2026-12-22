/* Requests sent to both firmware images. A frame excludes the CRC, which the
 * harness appends; KIND_BAD_CRC sends a wrong one. KIND_TICK advances the
 * application by frame[0] one-second ticks. */
#ifndef SCENARIOS_H
#define SCENARIOS_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum kind { KIND_REQ, KIND_BAD_CRC, KIND_TICK };
struct step { enum kind kind; const char *name; uint8_t len; uint8_t frame[24]; };
struct scenario { const char *name; const struct step *steps; size_t count; };

#define U 0x0A
#define REQ(n, ...) {KIND_REQ, n, sizeof((uint8_t[]){__VA_ARGS__}), {__VA_ARGS__}}
#define TICK(n) {KIND_TICK, "tick", 1, {n}}

static const struct step s_input[] = {
	REQ("before first sample", U, 4, 0, 0, 0, 3), TICK(1),
	REQ("first sample", U, 4, 0, 0, 0, 3), TICK(2),
	REQ("negative temperature", U, 4, 0, 0, 0, 1),
	REQ("last register", U, 4, 0, 2, 0, 1),
	REQ("past the end", U, 4, 0, 3, 0, 1),
	REQ("block crossing the end", U, 4, 0, 2, 0, 2),
};
static const struct step s_holding[] = {
	REQ("defaults", U, 3, 0, 0, 0, 3),
	REQ("write threshold", U, 6, 0, 1, 0xFE, 0x0C),
	REQ("read threshold", U, 3, 0, 1, 0, 1),
	REQ("write two", U, 16, 0, 0, 0, 2, 4, 0, 5, 0x08, 0x98),
	REQ("read two", U, 3, 0, 0, 0, 2),
	REQ("period zero", U, 6, 0, 0, 0, 0),
	REQ("period unchanged", U, 3, 0, 0, 0, 1),
	REQ("address past the end", U, 6, 0, 3, 0, 1),
	REQ("read past the end", U, 3, 0, 3, 0, 1),
};
static const struct step s_coils[] = {
	REQ("defaults", U, 1, 0, 0, 0, 2),
	REQ("enable alarm", U, 5, 0, 0, 0xFF, 0),
	REQ("read back", U, 1, 0, 0, 0, 2), TICK(4),
	REQ("alarm status", U, 4, 0, 1, 0, 2),
	REQ("write both", U, 15, 0, 0, 0, 2, 1, 0x02),
	REQ("after write both", U, 1, 0, 0, 0, 2),
	REQ("count cleared", U, 4, 0, 1, 0, 2),
	REQ("past the end", U, 5, 0, 2, 0xFF, 0),
};
static const struct step s_discrete[] = {
	REQ("discrete inputs are not provided", U, 2, 0, 0, 0, 1),
};
static const struct step s_link[] = {
	REQ("other unit", 0x0B, 3, 0, 0, 0, 1),
	{KIND_BAD_CRC, "bad crc", 6, {U, 3, 0, 0, 0, 1}},
	REQ("still answering", U, 3, 0, 0, 0, 1),
	REQ("broadcast write", 0, 6, 0, 2, 0x12, 0x34),
	REQ("broadcast took effect", U, 3, 0, 2, 0, 1),
	REQ("unknown function", U, 0x41, 0, 0),
	REQ("diagnostics are not provided", U, 8, 0, 0, 0x12, 0x34),
	REQ("high address", U, 3, 0x13, 0x88, 0, 2),
};
static const struct step s_partial[] = {
	REQ("block write crossing the end", U, 16, 0, 2, 0, 2, 4, 0xAA, 0xAA, 0xBB, 0xBB),
	REQ("register after the rejected write", U, 3, 0, 2, 0, 1),
};
/* A rejected block changes nothing and leaves nothing behind for the next one. */
static const struct step s_blocks[] = {
	REQ("one register too many", U, 16, 0, 0, 0, 4, 8, 0, 9, 0x11, 0x11, 0x22, 0x22, 0x33, 0x33),
	REQ("all three unchanged", U, 3, 0, 0, 0, 3),
	REQ("first value rejected", U, 16, 0, 0, 0, 2, 4, 0, 0, 0x44, 0x44),
	REQ("both unchanged", U, 3, 0, 0, 0, 2),
	REQ("single write after a rejected block", U, 6, 0, 2, 0x55, 0x55),
	REQ("only that register changed", U, 3, 0, 0, 0, 3),
	REQ("broadcast block crossing the end", 0, 16, 0, 1, 0, 3, 6, 0x66, 0x66, 0x77, 0x77, 0x88, 0x88),
	REQ("broadcast changed nothing", U, 3, 0, 0, 0, 3),
	REQ("broadcast block", 0, 16, 0, 1, 0, 2, 4, 0x66, 0x66, 0x77, 0x77),
	REQ("broadcast block took effect", U, 3, 0, 0, 0, 3),
};
/* Runs without any register callback. */
static const struct step s_answers[] = {
	REQ("other unit", 0x0B, 0x41, 0, 0),
	{KIND_BAD_CRC, "bad crc", 4, {U, 0x41, 0, 0}},
	REQ("unknown function", U, 0x41, 0, 0),
};
/* Held out from the repair loop; used once on the final candidate. */
static const struct step s_heldout[] = {
	TICK(3), REQ("three samples", U, 4, 0, 0, 0, 3),
	REQ("slow down", U, 6, 0, 0, 0, 2), TICK(3),
	REQ("one more sample", U, 4, 0, 2, 0, 1),
	REQ("write three", U, 16, 0, 0, 0, 3, 6, 0x0E, 0x10, 0x80, 0, 0x7F, 0xFF),
	REQ("read three", U, 3, 0, 0, 0, 3),
	REQ("coil on", U, 5, 0, 0, 0xFF, 0),
	REQ("status with lowest threshold", U, 4, 0, 1, 0, 1),
	REQ("coil off", U, 5, 0, 0, 0, 0),
	REQ("status after coil off", U, 4, 0, 1, 0, 1),
	REQ("discrete high address", U, 2, 0x20, 0, 0, 8),
};
#define S(n) {#n, s_##n, sizeof(s_##n) / sizeof(s_##n[0])}
static const struct scenario scenarios[] = {
	S(input), S(holding), S(coils), S(discrete), S(link), S(partial), S(blocks),
	S(answers), S(heldout)};

static inline const struct scenario *scenario_by_name(const char *name)
{
	for (size_t i = 0; i < sizeof(scenarios) / sizeof(scenarios[0]); i++) {
		if (name && strcmp(name, scenarios[i].name) == 0) {
			return &scenarios[i];
		}
	}
	return NULL;
}

static inline size_t frame_with_crc(const struct step *s, uint8_t *out)
{
	uint16_t crc = 0xFFFF;
	for (size_t i = 0; i < s->len; i++) {
		out[i] = s->frame[i];
		crc ^= s->frame[i];
		for (int b = 0; b < 8; b++) {
			crc = (crc & 1) ? (crc >> 1) ^ 0xA001 : crc >> 1;
		}
	}
	if (s->kind == KIND_BAD_CRC) {
		crc ^= 0x5555;
	}
	out[s->len] = crc & 0xFF;
	out[s->len + 1] = crc >> 8;
	return s->len + 2u;
}
#endif
