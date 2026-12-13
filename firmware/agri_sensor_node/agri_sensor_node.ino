/*
  AgriSense IoT Field Node  -  Arduino Nano
  -----------------------------------------
  Sensors
    DHT11            -> air temperature (°C) + relative humidity (%)   data pin D2
    DS18B20 probe    -> soil temperature (°C)                          data pin D3  (needs 4.7k pull-up to 5V)
    Soil moisture    -> analog value 0-1023 (higher = drier)           AO pin A0

  Output (USB serial, 9600 baud) - one JSON object per line every 2 s:
    {"node":"field-01","seq":12,"air_t":28.0,"hum":61.0,"soil_t":26.44,"soil_raw":612}

  Missing / failed readings are sent as null so the server can flag them.

  Libraries (Arduino IDE -> Sketch -> Include Library -> Manage Libraries):
    - "DHT sensor library" by Adafruit (also installs "Adafruit Unified Sensor")
    - "OneWire" by Paul Stoffregen
    - "DallasTemperature" by Miles Burton
*/

#include <DHT.h>
#include <OneWire.h>
#include <DallasTemperature.h>

#define DHT_PIN        2
#define DHT_TYPE       DHT11
#define ONE_WIRE_PIN   3
#define SOIL_PIN       A0
#define LED_PIN        LED_BUILTIN

const char*         NODE_ID     = "field-01";
const unsigned long INTERVAL_MS = 2000;   // DHT11 needs >= 1 s between reads
const uint8_t       SOIL_SAMPLES = 10;    // average out ADC noise

DHT dht(DHT_PIN, DHT_TYPE);
OneWire oneWire(ONE_WIRE_PIN);
DallasTemperature ds18b20(&oneWire);

unsigned long lastSend = 0;
unsigned long seq = 0;

int readSoilRaw() {
  long sum = 0;
  for (uint8_t i = 0; i < SOIL_SAMPLES; i++) {
    sum += analogRead(SOIL_PIN);
    delay(5);
  }
  return (int)(sum / SOIL_SAMPLES);
}

void printFloatOrNull(const char* key, float v, uint8_t decimals, bool valid) {
  Serial.print('"'); Serial.print(key); Serial.print("\":");
  if (valid) Serial.print(v, decimals); else Serial.print("null");
}

void setup() {
  Serial.begin(9600);
  pinMode(LED_PIN, OUTPUT);
  dht.begin();
  ds18b20.begin();
  ds18b20.setResolution(11);              // 0.125 °C steps, ~375 ms conversion
  Serial.print(F("{\"node\":\""));
  Serial.print(NODE_ID);
  Serial.print(F("\",\"event\":\"boot\",\"ds18b20_count\":"));
  Serial.print(ds18b20.getDeviceCount());
  Serial.println('}');
}

void loop() {
  if (millis() - lastSend < INTERVAL_MS) return;
  lastSend = millis();
  digitalWrite(LED_PIN, HIGH);

  float hum  = dht.readHumidity();
  float airT = dht.readTemperature();

  ds18b20.requestTemperatures();
  float soilT = ds18b20.getTempCByIndex(0);
  bool soilOk = (soilT != DEVICE_DISCONNECTED_C) && soilT > -55 && soilT < 125;

  int soilRaw = readSoilRaw();

  Serial.print(F("{\"node\":\"")); Serial.print(NODE_ID); Serial.print(F("\","));
  Serial.print(F("\"seq\":")); Serial.print(seq++); Serial.print(',');
  printFloatOrNull("air_t",  airT,  1, !isnan(airT)); Serial.print(',');
  printFloatOrNull("hum",    hum,   1, !isnan(hum));  Serial.print(',');
  printFloatOrNull("soil_t", soilT, 2, soilOk);       Serial.print(',');
  Serial.print(F("\"soil_raw\":")); Serial.print(soilRaw);
  Serial.println('}');

  digitalWrite(LED_PIN, LOW);
}
