# Pitch research: why early crop-health warning matters

Collected for the AICUXORA 2027 deck (problem, market and competition slides). Check each figure against its source before quoting it on a slide.

## The problem

| Figure | Source |
|---|---|
| Pests, diseases and weeds cause losses of about 20–40% of global farm productivity. | Neural-network early and late blight identification in tomato, *Science Progress* 2024 (PMC11401150) – https://pmc.ncbi.nlm.nih.gov/articles/PMC11401150/ |
| About 85% of crop diseases are caused by fungi and fungus-like organisms (late blight is one). | same |
| In a two-year Karnataka trial, late blight cut tomato yield by 79.5% (NS501) and 75.5% (Arka Rakshak), against 12.8% for the resistant hybrid Arka Abhed. | Kumar et al. 2022, "Tomato late blight yield loss assessment and risk aversion with resistant hybrid" – https://www.redalyc.org/journal/5770/577073682013/html/ |

## Where we start: Kolar, Karnataka

| Figure | Source |
|---|---|
| Kolar has about 16% of Karnataka's tomato area but about 28% of its production (high yield, ~56.5 t/ha). | Arun et al. 2019, "Performance of Tomato Marketing in Kolar Mandi of Karnataka" – https://www.cabidigitallibrary.org/doi/pdf/10.5555/20203073649 |
| Kolar has the largest tomato area and production in the state. | Bhat 2019, "a case of tomato farmers in Kolar district of Karnataka" – https://www.sadhnahp.com/storage/articles/August2025/fQSnXzrLcCUfsvm.pdf |
| The Kolar APMC is one of Asia's largest tomato markets. | Hortidaily – https://www.hortidaily.com/article/9867829/kolar-tomato-market-faces-space-constraints-during-peak-season/ |

## What exists, and the gap

| Finding | Source |
|---|---|
| A review of 17 plant-disease apps found 35% need an uninterrupted internet connection, hard for village farmers; most lack basic functions such as severity estimation. | Siddiqua et al. 2022, *Agronomy* 12(8):1869 – https://www.mdpi.com/2073-4395/12/8/1869 |
| Plantix (the best-known app in India) reports over 90% accuracy, but results depend on light, image sharpness, crop and where the symptoms are on the plant. | IJCRT functional evaluation of Plantix – https://ijcrt.org/fulltext.php?paper=IJCRTBJ02023 |
| Plantix covers hundreds of diseases across many crops and relies on a community for expert answers. | Plantix – https://plantix.net/en/ ; CGIAR case study – https://bigdata.cgiar.org/digital-intervention/plant-disease-diagnosis-using-artificial-intelligence-a-case-study-on-plantix/ |

## How AgriSense answers the gap (our own measurements, docs/evaluation.md)

- Photo-only models fall apart in the field: lab-trained model 98.1% on lab photos, 25.5% on real field photos; retrained model 57.4% on field photos.
- Instead of guessing, AgriSense checks the photo first (99% of blurred photos caught), answers alone only when confident and stable (42% of field photos, 75% right), and sends the rest to an expert.
- Weather plus field notes lift accuracy from 55.6% to 63.1% (F1 0.546 → 0.619) over the photo alone.
- Late blight warned a median of 8 days before the outbreak (86% detected at the 0.65 risk threshold).
- Works offline on a laptop in the village; the farmer gets the answer in Kannada, Hindi or English on WhatsApp or Telegram; no pesticide names, integrated pest management steps only.

Not found: an official AICUXORA 2027 page (the search only returned unrelated results), so the rules come from the organisers' screenshot.
