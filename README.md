# AgriSense

**A smart-farm dashboard that turns live sensor readings and 19 years of crop data into simple decisions: what to grow, when to water, and how to protect the crop.**

An Arduino in the field sends temperature, humidity and soil readings every 2 seconds. A Python server checks each reading, stores it, and combines it with government crop records, soil tests, weather data and leaf photos. Machine learning then recommends crops, forecasts yield and spots leaf disease, all on one dashboard that runs on your own computer.

No Arduino? It runs with a built-in simulator.

![Live field](docs/screenshots/live.jpg)

## Features

| Tab | What it does |
|---|---|
| **Live field** | Live readings every 2 s, irrigation advice that waits for forecast rain, disease-risk scores, anomaly detection and alerts |
| **History** | Every reading stored in a SQLite database. Filter by date, show anomalies only, export to CSV or Google Sheets |
| **Crop advisor** | Recommends the best of 22 crops from a soil test and the live climate (Random Forest, 99.3% accuracy), and explains why |
| **Yield forecast** | Predicts yield (t/ha) for any Indian district, crop and season (gradient boosting, R² 0.89 on unseen years), with drought what-ifs |
| **Leaf disease** | Upload or photograph a tomato leaf: names the disease (YOLO CNN, 98.1% accuracy), maps the damage and suggests treatment |
| **Data engine** | The data pipeline at work: run a MapReduce job, compare CSV with Parquet, query everything with SQL |

Optional extras: a **Telegram bot** (via [n8n](https://n8n.io)) for status, weather, daily reports, alerts and leaf photos, and automatic **Google Sheets** sync.

| | |
|---|---|
| ![Crop advisor](docs/screenshots/crop.jpg) | ![Yield forecast](docs/screenshots/yield.jpg) |
| ![Leaf disease](docs/screenshots/leaf.jpg) | ![Data engine](docs/screenshots/data.jpg) |

## Quick start

You need **Python 3.11 or newer**.

```bash
git clone https://github.com/<your-username>/agrisense.git
cd agrisense
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python server/app.py
```

The dashboard opens at **http://localhost:8000**. On the first start it builds the data lake from `data/raw` (about 20 seconds). The trained models are included, so nothing else needs training.

On Windows you can instead double-click `setup_windows.bat` once, then `start_demo.bat`.

Useful options:

```bash
python server/app.py --sim            # always use the simulator
python server/app.py --port COM5      # use a specific serial port (/dev/ttyUSB0 on Linux)
python server/app.py --host 0.0.0.0   # open the dashboard from a phone on the same Wi-Fi
```

The badge in the header shows **Arduino on COMx** (green) or **Simulated sensors** (amber). Plug the board in while the server runs and it switches over within a few seconds. The simulator has buttons such as *Water the soil*, *Heat wave* and *Sensor fault* to try the alerts.

## Hardware (optional)

| Part | Connects to |
|---|---|
| Arduino Nano | USB to the computer |
| DHT11 (air temperature + humidity) | data pin **D2** |
| DS18B20 waterproof probe (soil temperature) | data pin **D3**, plus a **4.7 kΩ resistor** from data to 5V |
| Analog soil moisture sensor | **A0** |

![Wiring](docs/wiring.png)

1. In the Arduino IDE, install the libraries **DHT sensor library** (Adafruit), **OneWire** and **DallasTemperature**.
2. Open `firmware/agri_sensor_node/agri_sensor_node.ino`, choose **Arduino Nano** (for most clones: *ATmega328P (Old Bootloader)*) and upload.
3. The Serial Monitor at 9600 baud should show one JSON line every 2 seconds. Close it before starting the server.
4. On the **Live field** tab, calibrate the soil sensor once: *Set dry point* in air, *Set wet point* in water.

## How it works

```mermaid
flowchart LR
  subgraph Batch["Batch layer: history"]
    R[Raw CSVs<br/>crop stats, soil tests] --> I[Chunked ingest<br/>+ cleaning]
    I --> L[(Parquet lake<br/>partitioned by state)]
    L --> M[MapReduce / Spark]
    L --> T[Model training]
  end
  subgraph Speed["Speed layer: live"]
    A[Arduino<br/>every 2 s] --> Q[Quality rules +<br/>anomaly model]
    Q --> W[(SQLite<br/>warehouse)]
  end
  T --> S[FastAPI server]
  W --> S
  M --> S
  S --> D[Dashboard<br/>WebSocket]
  S --> B[Telegram bot<br/>via n8n]
  S --> G[Google Sheets]
```

- **Ingest:** the 15 MB crop CSV is read in 40,000-row chunks, cleaned (18,452 bad rows removed) and written as Parquet, one folder per state.
- **Live stream:** each reading is checked against sensor limits, scored by an anomaly model (robust covariance), stored in SQLite and pushed to the browser over a WebSocket.
- **Decisions:** irrigation and disease-risk rules use the live readings and the Open-Meteo forecast. The three ML models are trained offline and loaded at start-up.

## Models

| Model | Data | Method | Result (on data it never saw) |
|---|---|---|---|
| Crop recommendation | 2,200 soil and climate records, 22 crops | Random Forest, chosen from 6 algorithms | 99.3% accuracy |
| Yield forecast | 2.27 lakh district records, 1997–2015 | Histogram gradient boosting, trained on 1997–2011 and tested on 2012–2015 | R² 0.888 (baseline 0.851), median error 15.4% |
| Leaf disease | 3,199 tomato leaf photos, 10 classes | YOLO11n-cls CNN, exported to ONNX (6 MB, runs on CPU) | 98.1% accuracy |

Metrics for every model are in `models/*_metrics.json` and on the **Data engine** tab.

## Rebuilding from the raw data

Everything below is optional; the repository already contains the trained models.

```bash
python build_all.py                          # data lake -> MapReduce analytics -> crop, yield and fallback leaf models
python pipeline/04_fetch_weather.py          # download 19 years of weather per state and retrain yield (needs internet)
python pipeline/05_train_leaf_yolo.py        # retrain the leaf model (needs the leaf photos, see below)
python pipeline/spark_job.py                 # the same analytics on Apache Spark (pip install pyspark, Java 17)
```

The leaf training photos (about 59 MB) are not in the repository. To retrain, download the tomato classes of [PlantVillage](https://github.com/spMohanty/PlantVillage-Dataset) into `data/raw/leaves/` (one folder per class). The 20 photos in `samples/leaves` are enough to try the model.

## Telegram bot (optional)

The bot is an n8n workflow: `docs/n8n_agrisense_bot.json`.

| Send | Reply |
|---|---|
| `/status` | live readings, irrigation advice and disease risk |
| `/weather` | weather at the field now, today and tomorrow |
| `/report` | yesterday's summary, alerts and what to do today (also sent daily at 7 AM) |
| `/alerts on` or `/alerts off` | start or stop automatic alerts |
| a leaf photo | the diagnosis, % of the leaf affected and treatment, with the symptom map |

1. In Telegram, message **@BotFather**, send `/newbot` and copy the token.
2. Start AgriSense and n8n (`npx n8n`), then open http://localhost:5678.
3. Import `docs/n8n_agrisense_bot.json`, paste the token into the **Bot settings** node, and publish the workflow. Keep only one copy active.
4. Send `/start`, then `/alerts on` to your bot.

The workflow polls Telegram every 2 seconds, so it works on `localhost` without a public URL.

## Google Sheets (optional)

On the **History** tab, open **Google Sheets** and follow the steps: paste the generated Apps Script into a new sheet, deploy it as a web app, and paste its URL back. New readings are then appended automatically.

## Project structure

```
agrisense/
├── server/
│   ├── app.py               FastAPI server: serial reader, WebSocket, REST API
│   └── static/index.html    the dashboard (single page, Chart.js)
├── agrisense/               Python package
│   ├── models.py            train and load the ML models
│   ├── rules.py             irrigation, disease-risk and data-quality rules
│   ├── anomaly.py           anomaly detection for the sensor stream
│   ├── warehouse.py         SQLite storage, backups, CSV export
│   ├── bigdata.py           Data engine tab: pruning, benchmarks, compaction, SQL console
│   ├── mrjob.py             the MapReduce job
│   ├── leaf_yolo.py         YOLO leaf model (ONNX Runtime)
│   ├── alerts.py            alert cooldowns and delivery
│   └── gsheets.py           Google Sheets sync
├── pipeline/                ingest, analytics, weather download, model training, Spark job
├── firmware/                Arduino sketch
├── models/                  trained models and their metrics
├── data/raw/                source datasets
├── data/analytics/          precomputed analytics and data-quality report
├── samples/leaves/          20 test leaf photos
├── docs/                    wiring diagram, screenshots, n8n workflow
└── build_all.py             rebuild the lake, analytics and models
```

Files created at runtime and kept out of git (see `.gitignore`): the Parquet lake, the SQLite database and its backups, sensor calibration, and the Telegram and Google Sheets settings.

## Data sources

- District-wise crop production statistics, Government of India ([data.gov.in](https://data.gov.in)), 1997–2015, and the crop recommendation dataset, both as published in [Harvestify](https://github.com/Gladiator07/Harvestify)
- [PlantVillage](https://github.com/spMohanty/PlantVillage-Dataset) leaf images (Hughes and Salathé), tomato subset
- Weather forecast from [Open-Meteo](https://open-meteo.com); historical weather from ERA5 (Copernicus / ECMWF) via Open-Meteo and from [NASA POWER](https://power.larc.nasa.gov)

## Limitations

- The leaf model was trained on lab photos with plain backgrounds; real field photos will score lower.
- The DHT11 is a low-cost sensor (±2 °C, ±5% humidity), and resistive soil probes corrode over time.
- Historical weather is a state-level average, and the crop records end in 2015.
- N, P, K and pH come from a soil test card, not from a sensor.

## License

[MIT](LICENSE)
