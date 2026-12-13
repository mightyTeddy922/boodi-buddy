// Uno 20핀 전부 사용. 배선 전에 실물 모듈 핀과 대조할 것 (hardware/README.md).
#pragma once
// 0, 1: USB 시리얼
#define PIN_GPS_RX 2   // GPS TX -> Uno (GPS 모듈로 보내는 선은 쓰지 않음)
#define PIN_VIB 3
#define PIN_DHT 4
#define PIN_LED_R 5
#define PIN_LED_G 6
#define PIN_TFT_DC 7
#define PIN_BUZZER 8
#define PIN_LED_B 9
#define PIN_TFT_CS 10
#define PIN_TFT_MOSI 11
#define PIN_OK 12      // 택트 스위치. SPI MISO 자리지만 LCD는 쓰기 전용
#define PIN_TFT_SCK 13
#define PIN_JOY_X A0
#define PIN_JOY_Y A1
#define PIN_LIGHT A2
#define PIN_JOY_SW A3
#define PIN_TFT_RST A4
#define PIN_MUTE A5    // 슬라이드 스위치 (신청서 기준 효과음 켜기·끄기)
// LCD 신호 5개(CS·DC·RST·MOSI·SCK)는 CD74HC4050E로 3.3V 변환
