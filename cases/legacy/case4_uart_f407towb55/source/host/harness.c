/*
 * Runs one board's uart_port.c on a PC, together with ST's own HAL driver.
 *
 * The register addresses of the chip are ordinary memory here. The driver writes
 * its settings there, and the harness reads them back to work out what a PC on
 * the other end of the serial line receives.
 *
 *   harness --scenario pins|settings|lines|busy|heldout --trace FILE
 */
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "app.h"
#include "uart_port.h"

#if defined(STM32F407xx)
#define UART            USART2
#define UART_CLOCKED()  __HAL_RCC_USART2_IS_CLK_ENABLED()
#define UART_HZ()       HAL_RCC_GetPCLK1Freq()
#define DATA            (UART->DR)
#define FLAGS           (UART->SR)
#define READY           (UART_FLAG_TXE | UART_FLAG_TC)
#define PORT            GPIOA
#define PORT_CLOCKED()  __HAL_RCC_GPIOA_IS_CLK_ENABLED()
#define PIN             2U
#define FRAME_BITS(cr1) (((cr1) & USART_CR1_M) != 0U ? 9 : 8)
#else
#define UART            USART1
#define UART_CLOCKED()  __HAL_RCC_USART1_IS_CLK_ENABLED()
#define UART_HZ()       HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_USART1)
#define DATA            (UART->TDR)
#define FLAGS           (UART->ISR)
#define READY           (UART_FLAG_TXE | UART_FLAG_TC | UART_FLAG_TEACK | UART_FLAG_REACK)
#define PORT            GPIOB
#define PORT_CLOCKED()  __HAL_RCC_GPIOB_IS_CLK_ENABLED()
#define PIN             6U
#define FRAME_BITS(cr1) (((cr1) & USART_CR1_M1) != 0U ? 7 : ((cr1) & USART_CR1_M0) != 0U ? 9 : 8)
#endif
#define EMPTY 0xFFFFU       /* no driver writes this value to the data register */

static FILE *trace;
static uint32_t now;        /* simulated time: each look at the clock takes 1 ms */
static bool busy;           /* the transmitter accepts no data */
static uint8_t line[600];   /* what the PC on the line received */
static size_t received;

static uint32_t pin_mode(void) { return PORT->MODER >> (2U * PIN) & 3U; }
static uint32_t pin_function(void) { return PORT->AFR[PIN / 8U] >> (4U * (PIN % 8U)) & 15U; }

static bool transmitting(void)
{
  const uint32_t on = USART_CR1_UE | USART_CR1_TE;
  return UART_CLOCKED() && (UART->CR1 & on) == on;
}

/* Runs at every function entry of the HAL and at every look at the clock: takes
 * the byte the driver has written since, then shows it the state of the UART. */
static void uart_step(void)
{
  if (DATA != EMPTY) {
    if (transmitting() && PORT_CLOCKED() && pin_mode() == 2U && pin_function() == 7U && received < sizeof line) {
      line[received++] = (uint8_t)DATA;
    }
    DATA = EMPTY;
  }
  FLAGS = transmitting() && !busy ? READY : 0U;
}

void __cyg_profile_func_enter(void *function, void *caller)
{
  (void)function;
  (void)caller;
  uart_step();
}

void __cyg_profile_func_exit(void *function, void *caller)
{
  (void)function;
  (void)caller;
}

uint32_t HAL_GetTick(void)
{
  uart_step();
  return ++now;
}

/* "115200 8N1", from the registers. A PC accepts a baud rate within 2 percent.
 * Anything else that changes the signal, such as flow control or inversion, is added. */
static const char *settings(void)
{
  static char text[80];
  const uint32_t cr1 = UART->CR1, brr = UART->BRR;
  const uint32_t flow = UART->CR3 & (USART_CR3_CTSE | USART_CR3_RTSE), other = UART->CR2 & ~USART_CR2_STOP;
  double baud = brr == 0U ? 0.0 : (double)UART_HZ();
  int bits = FRAME_BITS(cr1);
  const char parity = (cr1 & USART_CR1_PCE) == 0U ? 'N' : (cr1 & USART_CR1_PS) == 0U ? 'E' : 'O';
  static const char *const stop[] = {"1", "0.5", "2", "1.5"};

#if defined(USART_PRESC_PRESCALER)
  static const uint16_t divider[] = {1, 2, 4, 6, 8, 10, 12, 16, 32, 64, 128, 256, 256, 256, 256, 256};
  baud /= divider[UART->PRESC & USART_PRESC_PRESCALER];
#endif
  if (brr != 0U) {
    baud = (cr1 & USART_CR1_OVER8) == 0U ? baud / brr : 2.0 * baud / ((brr & 0xFFF0U) | (brr & 7U) << 1);
  }
  if (baud > 115200 * 0.98 && baud < 115200 * 1.02) {
    baud = 115200;
  }
  if (parity != 'N') {
    bits--;                 /* the parity bit takes the place of a data bit */
  }
  int n = snprintf(text, sizeof text, "%.0f %d%c%s", baud, bits, parity,
                   stop[(UART->CR2 & USART_CR2_STOP) >> USART_CR2_STOP_Pos]);
  if (flow != 0U || other != 0U) {
    snprintf(text + n, sizeof text - (size_t)n, " with CR3 bits %x and CR2 bits %x", (unsigned)flow, (unsigned)other);
  }
  return text;
}

#if !defined(STM32F407xx)
/* The clock selection function of the HAL refers to this for the real-time clock. */
void HAL_PWR_EnableBkUpAccess(void) {}
#endif

static void report_send(bool ok, uint32_t started)
{
  fprintf(trace, "{\"event\":\"send\",\"returned\":%s,\"waited_ms\":%u,\"settings\":\"%s\",\"received\":\"",
          ok ? "true" : "false", (now - started) / 10U * 10U, settings());
  for (size_t i = 0U; i < received; i++) {
    const bool plain = line[i] >= ' ' && line[i] <= '~' && line[i] != '"' && line[i] != '\\';
    fprintf(trace, plain ? "%c" : "\\u%04x", line[i]);
  }
  fputs("\"}\n", trace);
  received = 0U;
}

static void send_sample(uint32_t n)
{
  const uint32_t started = now;
  report_send(app_send(app_sample(n)), started);
}

static void never_returned(int signal_number)
{
  static const char text[] = "FAIL: uart_port.c did not return within 10 s\n";
  (void)signal_number;
  (void)!write(STDOUT_FILENO, text, sizeof text - 1U);
  _exit(1);
}

static bool run(const char *scenario)
{
  const bool started = uart_port_init();

  if (strcmp(scenario, "pins") == 0) {
    static const char *const mode[] = {"input", "output", "alternate", "analog"};
    fprintf(trace, "{\"event\":\"tx_pin\",\"port_clock\":%s,\"uart_clock\":%s,\"mode\":\"%s\",\"function\":%u,\"open_drain\":%s}\n",
            PORT_CLOCKED() ? "true" : "false", UART_CLOCKED() ? "true" : "false", mode[pin_mode()], pin_function(),
            (PORT->OTYPER >> PIN & 1U) != 0U ? "true" : "false");
  } else if (strcmp(scenario, "settings") == 0) {
    fprintf(trace, "{\"event\":\"init\",\"returned\":%s,\"transmitter_on\":%s,\"settings\":\"%s\"}\n",
            started ? "true" : "false", transmitting() ? "true" : "false", settings());
  } else if (strcmp(scenario, "lines") == 0) {
    for (uint32_t n = 0U; n < 6U; n++) {
      send_sample(n);
    }
  } else if (strcmp(scenario, "busy") == 0) {
    send_sample(0U);
    busy = true;
    send_sample(1U);
    busy = false;
    send_sample(2U);
  } else if (strcmp(scenario, "heldout") == 0) {     /* every byte value, longer than any line above */
    uint8_t block[512];
    for (size_t i = 0U; i < sizeof block; i++) {
      block[i] = (uint8_t)(i * 7U);
    }
    const bool all = uart_port_send(block, sizeof block);
    report_send(all, now);
    const bool one = uart_port_send(block, 1U);
    report_send(one, now);
  } else {
    return false;
  }
  return true;
}

int main(int argc, char **argv)
{
  void *const registers = (void *)0x40000000;
  const char *scenario = "", *file = "/dev/stdout";

  for (int i = 1; i + 1 < argc; i += 2) {
    if (strcmp(argv[i], "--scenario") == 0) {
      scenario = argv[i + 1];
    } else if (strcmp(argv[i], "--trace") == 0) {
      file = argv[i + 1];
    }
  }
  if (mmap(registers, 0x20000000, PROT_READ | PROT_WRITE,
           MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0) != registers) {
    perror("cannot place the registers at 0x40000000");
    return 2;
  }
#if !defined(STM32F407xx)
  RCC->CR = RCC_CR_MSION | RCC_CR_MSIRDY | RCC_CR_MSIRANGE_6;   /* reset value: 4 MHz internal clock */
#endif
  DATA = EMPTY;
  trace = fopen(file, "w");
  if (trace == NULL) {
    perror(file);
    return 2;
  }
  signal(SIGALRM, never_returned);
  alarm(10);
  if (!run(scenario)) {
    printf("FAIL: unknown scenario \"%s\"\n", scenario);
    return 2;
  }
  fprintf(trace, "{\"event\":\"result\",\"scenario\":\"%s\"}\n", scenario);
  return fclose(trace) == 0 ? 0 : 2;
}
