#include "main.h"
#include "board.h"
#include "board_f407.h"
#include "port_bluenrgms.h"
#include "tsvc_port.h"
#include "temperature_app.h"

#if defined(TEMP_VARIANT_LIVE)
#define TEMP_CONFIG temperature_config_live
#else
#define TEMP_CONFIG temperature_config_fixture
#endif

void SystemClock_Config(void);

int main(void)
{
  /* (a) Initialisations at power-up. */
  HAL_Init();
  SystemClock_Config();
  board_f407_init();

  /* The TMP125 reads 0 degC until its first conversion (about 120 ms). */
  HAL_Delay(150U);

  if (port_bluenrgms_init() != 0U || port_ble_status() != 0) {
    board_led_fault(true);
    Error_Handler();   /* no BLE stack, nothing useful to do */
  }
  if(!temperature_init(&TEMP_CONFIG, HAL_GetTick()))Error_Handler();

  /* (b)..(e) run inside temperature_step(); the stack runs inside process(). */
  for (;;) {
    const uint32_t now = HAL_GetTick();
    port_bluenrgms_process(now);
    temperature_step(now);
  }
}

/* 168 MHz from the 16 MHz HSI, as in the legacy project: AHB 168 MHz,
 * APB1 42 MHz (SPI2), APB2 84 MHz (SPI1, ADC1). */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef osc = {0};
  RCC_ClkInitTypeDef clk = {0};

  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  osc.HSIState = RCC_HSI_ON;
  osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  osc.PLL.PLLState = RCC_PLL_ON;
  osc.PLL.PLLSource = RCC_PLLSOURCE_HSI;
  osc.PLL.PLLM = 16;
  osc.PLL.PLLN = 336;
  osc.PLL.PLLP = RCC_PLLP_DIV2;
  osc.PLL.PLLQ = 7;
  if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
    Error_Handler();
  }
  clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                  RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
  clk.APB1CLKDivider = RCC_HCLK_DIV4;
  clk.APB2CLKDivider = RCC_HCLK_DIV2;
  if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5) != HAL_OK) {
    Error_Handler();
  }
}

void Error_Handler(void)
{
  __disable_irq();
  for (;;) {
    /* Stop here; a debugger can read the state of temperature_app and tsvc. */
  }
}

#ifdef USE_FULL_ASSERT
void assert_failed(uint8_t *file, uint32_t line)
{
  (void)file;
  (void)line;
  Error_Handler();
}
#endif
