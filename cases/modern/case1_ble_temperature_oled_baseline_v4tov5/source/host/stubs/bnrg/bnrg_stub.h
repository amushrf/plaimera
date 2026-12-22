/*
 * bnrg_stub.h - the subset of X-CUBE-BLE1 v6.2.2 (BlueNRG-MS) and STM32 HAL
 * declarations that port_bluenrgms.c uses, for host builds only. Names,
 * values and structure layouts follow the pinned vendor headers
 * (includes/hci_const.h, bluenrg_gatt_aci.h, bluenrg_gap.h, link_layer.h,
 * bluenrg_gatt_server.h, bluenrg_hal_aci.h, bluenrg_def.h).
 */
#ifndef BNRG_STUB_H
#define BNRG_STUB_H

#include <stdint.h>

#define PACKED __attribute__((packed))

typedef uint8_t tBleStatus;
#define BLE_STATUS_SUCCESS                    0x00u
#define BLE_STATUS_ERROR                      0x47u
#define BLE_STATUS_INSUFFICIENT_RESOURCES     0x64u

#define HCI_EVENT_PKT                         0x04u
typedef struct PACKED { uint8_t type; uint8_t data[]; } hci_uart_pckt;
typedef struct PACKED { uint8_t evt; uint8_t plen; uint8_t data[]; } hci_event_pckt;

#define EVT_DISCONN_COMPLETE                  0x05u
typedef struct PACKED { uint8_t status; uint16_t handle; uint8_t reason; } evt_disconn_complete;

#define EVT_LE_META_EVENT                     0x3Eu
typedef struct PACKED { uint8_t subevent; uint8_t data[]; } evt_le_meta_event;
#define EVT_LE_CONN_COMPLETE                  0x01u
typedef struct PACKED
{
  uint8_t status;
  uint16_t handle;
  uint8_t role;
  uint8_t peer_bdaddr_type;
  uint8_t peer_bdaddr[6];
  uint16_t interval;
  uint16_t latency;
  uint16_t supervision_timeout;
  uint8_t master_clock_accuracy;
} evt_le_connection_complete;

#define EVT_VENDOR                            0xFFu
typedef struct PACKED { uint16_t ecode; uint8_t data[]; } evt_blue_aci;
#define EVT_BLUE_GATT_ATTRIBUTE_MODIFIED      0x0C01u
typedef struct PACKED
{
  uint16_t conn_handle;
  uint16_t attr_handle;
  uint8_t data_length;
  uint16_t offset;
  uint8_t att_data[];
} evt_gatt_attr_modified_IDB05A1;

#define AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST  0x07
#define AD_TYPE_COMPLETE_LOCAL_NAME           0x09
#define GAP_PERIPHERAL_ROLE_IDB05A1           0x01u
#define NO_WHITE_LIST_USE                     0x00u
#define STATIC_RANDOM_ADDR                    1u
#define ADV_IND                               0x00u
#define CHAR_PROP_READ                        0x02u
#define CHAR_PROP_NOTIFY                      0x10u
#define ATTR_PERMISSION_NONE                  0x00u
#define UUID_TYPE_128                         0x02u
#define PRIMARY_SERVICE                       0x01u
#define CHAR_VALUE_LEN_CONSTANT               0x00u
#define GATT_DONT_NOTIFY_EVENTS 0x00u
#define GATT_NOTIFY_ATTRIBUTE_WRITE           0x01u
#define CONFIG_DATA_RANDOM_ADDRESS            0x80u

void hci_init(void (*UserEvtRx)(void *pData), void *pConf);
void hci_user_evt_proc(void);
int hci_reset(void);

tBleStatus aci_gap_set_discoverable(uint8_t AdvType, uint16_t AdvIntervMin, uint16_t AdvIntervMax,
                                    uint8_t OwnAddrType, uint8_t AdvFilterPolicy, uint8_t LocalNameLen,
                                    const char *LocalName, uint8_t ServiceUUIDLen, uint8_t *ServiceUUIDList,
                                    uint16_t SlaveConnIntervMin, uint16_t SlaveConnIntervMax);
tBleStatus aci_gatt_init(void);
tBleStatus aci_gap_init_IDB05A1(uint8_t role, uint8_t privacy_enabled, uint8_t device_name_char_len,
                                uint16_t *service_handle, uint16_t *dev_name_char_handle,
                                uint16_t *appearance_char_handle);
tBleStatus aci_gatt_add_serv(uint8_t service_uuid_type, const uint8_t *service_uuid,
                             uint8_t service_type, uint8_t max_attr_records, uint16_t *serviceHandle);
tBleStatus aci_gatt_add_char(uint16_t serviceHandle, uint8_t charUuidType, const uint8_t *charUuid,
                             uint8_t charValueLen, uint8_t charProperties, uint8_t secPermissions,
                             uint8_t gattEvtMask, uint8_t encryKeySize, uint8_t isVariable,
                             uint16_t *charHandle);
tBleStatus aci_gatt_update_char_value(uint16_t servHandle, uint16_t charHandle, uint8_t charValOffset,
                                      uint8_t charValueLen, const void *charValue);
tBleStatus aci_hal_read_config_data(uint8_t offset, uint16_t data_len, uint8_t *data_len_out_p,
                                    uint8_t *data);

/* main.h / HAL subset */
void HAL_Delay(uint32_t ms);
uint32_t HAL_GetTick(void);

#endif /* BNRG_STUB_H */
