/*
 * wb_stub.h - the subset of STM32CubeWB v1.24.0 declarations that
 * custom_stm.c and custom_app.c use, for host builds only. Names, values and
 * layouts follow the pinned headers (tl.h, ble_types.h, ble_defs.h,
 * ble_vs_codes.h, svc_ctl.h, common_blesvc.h, hw_if.h, stm32_seq.h, the
 * BLE_Custom app_conf.h).
 */
#ifndef WB_STUB_H
#define WB_STUB_H

#include <stddef.h>
#include <stdint.h>

#define WB_PACKED __attribute__((packed))

typedef uint8_t tBleStatus;
#define BLE_STATUS_SUCCESS                    0x00u
#define BLE_STATUS_FAILED                     0x41u
#define BLE_STATUS_INSUFFICIENT_RESOURCES     0x64u

typedef struct WB_PACKED { uint8_t type; uint8_t data[1]; } hci_uart_pckt;
typedef struct WB_PACKED { uint8_t evt; uint8_t plen; uint8_t data[1]; } hci_event_pckt;
typedef struct WB_PACKED { uint16_t ecode; uint8_t data[1]; } evt_blecore_aci;
#define HCI_EVENT_PKT_TYPE                    0x04u
#define HCI_VENDOR_SPECIFIC_DEBUG_EVT_CODE    0xFFu
#define ACI_GATT_ATTRIBUTE_MODIFIED_VSEVT_CODE 0x0C01u
typedef struct WB_PACKED
{
  uint16_t Connection_Handle;
  uint16_t Attr_Handle;
  uint16_t Offset;
  uint16_t Attr_Data_Length;
  uint8_t Attr_Data[1];
} aci_gatt_attribute_modified_event_rp0;

typedef enum
{
  SVCCTL_EvtNotAck,
  SVCCTL_EvtAckFlowEnable,
  SVCCTL_EvtAckFlowDisable,
} SVCCTL_EvtAckStatus_t;
typedef SVCCTL_EvtAckStatus_t (*SVC_CTL_p_EvtHandler_t)(void *p_evt);
void SVCCTL_RegisterSvcHandler(SVC_CTL_p_EvtHandler_t pfBLE_SVC_Service_Event_Handler);

typedef enum { COMSVC_Notification = (1 << 0), COMSVC_Indication = (1 << 1) } COMSVC_ClientCharConfMask_t;

typedef union { uint16_t Service_UUID_16; uint8_t Service_UUID_128[16]; } Service_UUID_t;
typedef union { uint16_t Char_UUID_16; uint8_t Char_UUID_128[16]; } Char_UUID_t;

#define UUID_TYPE_128                         0x02u
#define PRIMARY_SERVICE                       0x01u
#define CHAR_PROP_READ                        0x02u
#define CHAR_PROP_NOTIFY                      0x10u
#define ATTR_PERMISSION_NONE                  0x00u
#define GATT_NOTIFY_ATTRIBUTE_WRITE           0x01u
#define CHAR_VALUE_LEN_CONSTANT               0x00u
#define AD_TYPE_COMPLETE_LOCAL_NAME           0x09u
#define AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST  0x07u
#define ADV_IND                               0x00u
#define NO_WHITE_LIST_USE                     0x00u

/* BLE_Custom app_conf.h values */
#define CFG_FAST_CONN_ADV_INTERVAL_MIN        (0x0080)
#define CFG_FAST_CONN_ADV_INTERVAL_MAX        (0x00A0)
#define CFG_BLE_ADDRESS_TYPE                  0x00u   /* GAP_PUBLIC_ADDR */
#define CFG_TS_TICK_VAL                       488u    /* us, RTCCLK/16 from LSE */
enum { CFG_TIM_PROC_ID_ISR = 0 };
enum { CFG_TASK_TEMPERATURE_TICK_ID = 5 };
enum { CFG_SCH_PRIO_0 = 0 };

tBleStatus aci_gatt_add_service(uint8_t Service_UUID_Type, const Service_UUID_t *Service_UUID,
                                uint8_t Service_Type, uint8_t Max_Attribute_Records,
                                uint16_t *Service_Handle);
tBleStatus aci_gatt_add_char(uint16_t Service_Handle, uint8_t Char_UUID_Type,
                             const Char_UUID_t *Char_UUID, uint16_t Char_Value_Length,
                             uint8_t Char_Properties, uint8_t Security_Permissions,
                             uint8_t GATT_Evt_Mask, uint8_t Enc_Key_Size, uint8_t Is_Variable,
                             uint16_t *Char_Handle);
tBleStatus aci_gatt_update_char_value(uint16_t Service_Handle, uint16_t Char_Handle,
                                      uint8_t Val_Offset, uint8_t Char_Value_Length,
                                      const uint8_t *Char_Value);
tBleStatus aci_gap_set_non_discoverable(void);
tBleStatus aci_gap_set_discoverable(uint8_t Advertising_Type, uint16_t Advertising_Interval_Min,
                                    uint16_t Advertising_Interval_Max, uint8_t Own_Address_Type,
                                    uint8_t Advertising_Filter_Policy, uint8_t Local_Name_Length,
                                    const uint8_t *Local_Name, uint8_t Service_Uuid_length,
                                    const uint8_t *Service_Uuid_List, uint16_t Conn_Interval_Min,
                                    uint16_t Conn_Interval_Max);

uint32_t HAL_GetTick(void);
void HAL_Delay(uint32_t ms);

/* stm32_seq.h */
#define UTIL_SEQ_RFU 0u
typedef uint32_t UTIL_SEQ_bm_t;
void UTIL_SEQ_RegTask(UTIL_SEQ_bm_t TaskId_bm, uint32_t Flags, void (*Task)(void));
void UTIL_SEQ_SetTask(UTIL_SEQ_bm_t TaskId_bm, uint32_t Task_Prio);

/* hw_if.h (timer server) */
typedef enum { hw_ts_SingleShot, hw_ts_Repeated } HW_TS_Mode_t;
typedef enum { hw_ts_Successful, hw_ts_Failed } HW_TS_ReturnStatus_t;
typedef void (*HW_TS_pTimerCb_t)(void);
HW_TS_ReturnStatus_t HW_TS_Create(uint32_t TimerProcessID, uint8_t *pTimerId,
                                  HW_TS_Mode_t TimerMode, HW_TS_pTimerCb_t pTimerCallBack);
void HW_TS_Start(uint8_t TimerID, uint32_t timeout_ticks);

#endif /* WB_STUB_H */
