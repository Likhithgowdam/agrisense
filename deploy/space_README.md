---
title: AgriSense
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: true
short_description: Early crop stress, pest and disease risk for farmers
---

# AgriSense

Early warning for crop stress, pests and disease. Check a leaf photo, see field risk on the map,
and get the next step to take.

Built for AICUXORA 2027 (Early Crop Stress, Pest and Disease Risk Intelligence).

- **Check:** photo of a leaf → disease result (YOLO11n-cls, ONNX) and what to do next
- **Map and queue:** field risk with weather from Open-Meteo, ERA5 and NASA POWER
- **Crop and yield:** crop recommendation and yield estimate from 2.27 lakh crop records
- **Live:** sensor readings (this hosted copy runs the sensor simulator)

Source: https://github.com/Likhithgowdam
