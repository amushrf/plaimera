/* Test-only sensor seam. The original BLE application remains byte-for-byte unchanged. */
#include "tmp125.h"
HAL_StatusTypeDef TMP125_ReadCenti(int16_t *centi)
{
 static const int16_t script[3]={2500,-525,3125};
 static unsigned index;
 if(centi==0)return HAL_ERROR;
 *centi=script[index];index=(index+1u)%3u;return HAL_OK;
}
