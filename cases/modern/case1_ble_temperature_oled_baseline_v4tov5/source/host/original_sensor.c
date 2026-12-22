#include "tmp125.h"
#include "temperature_contract.h"
unsigned original_reads=1,original_failures;
HAL_StatusTypeDef TMP125_ReadCenti(int16_t *centi){
 if(original_failures){--original_failures;return HAL_ERROR;}
 *centi=temperature_fixture[original_reads++%TEMP_FIXTURE_LEN];return HAL_OK;
}
