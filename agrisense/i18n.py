"""Farmer advisory in English, Kannada and Hindi.

Messages are assembled from fixed, reviewed phrases (no machine translation at run time), so the same
advice reads the same way every time and works offline. Every IPM step in risk.IPM has a translation here;
a missing one falls back to English rather than failing.
"""
from __future__ import annotations

LANGS = {"en": "English", "kn": "ಕನ್ನಡ", "hi": "हिंदी"}

PROBLEM = {
    "Healthy": ("ಆರೋಗ್ಯಕರ", "स्वस्थ"),
    "Late blight": ("ಲೇಟ್ ಬ್ಲೈಟ್ (ಅಂಗಮಾರಿ)", "पछेती झुलसा (लेट ब्लाइट)"),
    "Early blight": ("ಅರ್ಲಿ ಬ್ಲೈಟ್ (ಎಲೆ ಚುಕ್ಕೆ ಅಂಗಮಾರಿ)", "अगेती झुलसा (अर्ली ब्लाइट)"),
    "Bacterial spot": ("ಬ್ಯಾಕ್ಟೀರಿಯಾ ಎಲೆ ಚುಕ್ಕೆ ರೋಗ", "जीवाणु पत्ती धब्बा"),
    "Septoria leaf spot": ("ಸೆಪ್ಟೋರಿಯಾ ಎಲೆ ಚುಕ್ಕೆ", "सेप्टोरिया पत्ती धब्बा"),
    "Target Spot": ("ಟಾರ್ಗೆಟ್ ಸ್ಪಾಟ್ (ಉಂಗುರ ಚುಕ್ಕೆ)", "टारगेट स्पॉट (छल्लेदार धब्बा)"),
    "Leaf Mold": ("ಎಲೆ ಬೂಷ್ಟು", "पत्ती फफूंद (लीफ मोल्ड)"),
    "Spider mites": ("ಕೆಂಪು ನುಸಿ (ಜೇಡ ನುಸಿ)", "लाल मकड़ी (माइट)"),
    "Yellow leaf curl virus": ("ಎಲೆ ಮುದುಡು ನಂಜು ರೋಗ", "पीला पत्ती मोड़ वायरस"),
    "Mosaic virus": ("ಮೊಸಾಯಿಕ್ ನಂಜು ರೋಗ", "मोज़ेक वायरस"),
    "Water stress": ("ನೀರಿನ ಕೊರತೆ", "पानी की कमी"),
    "Heat stress": ("ಅತಿಯಾದ ಬಿಸಿಲಿನ ಒತ್ತಡ", "गर्मी का तनाव"),
    "Waterlogging": ("ನೀರು ನಿಲ್ಲುವಿಕೆ", "जलभराव"),
    "Nutrient deficiency": ("ಪೋಷಕಾಂಶ ಕೊರತೆ", "पोषक तत्वों की कमी"),
}

PHRASE = {
    "greet": ("Hello {name},", "ನಮಸ್ಕಾರ {name},", "नमस्ते {name},"),
    "greet0": ("Hello,", "ನಮಸ್ಕಾರ,", "नमस्ते,"),
    "plot": ("Plot: {plot}", "ಹೊಲ: {plot}", "खेत: {plot}"),
    "likely": ("Likely problem: {p}", "ಸಂಭಾವ್ಯ ಸಮಸ್ಯೆ: {p}", "संभावित समस्या: {p}"),
    "unsure": ("Not sure yet: {a} or {b}", "ಇನ್ನೂ ಖಚಿತವಿಲ್ಲ: {a} ಅಥವಾ {b}", "अभी पक्का नहीं: {a} या {b}"),
    "unsure1": ("Not sure yet: possibly {a}", "ಇನ್ನೂ ಖಚಿತವಿಲ್ಲ: {a} ಇರಬಹುದು", "अभी पक्का नहीं: शायद {a}"),
    "healthy": ("Your crop looks healthy.", "ನಿಮ್ಮ ಬೆಳೆ ಆರೋಗ್ಯವಾಗಿ ಕಾಣುತ್ತಿದೆ.", "आपकी फसल स्वस्थ दिख रही है।"),
    "retake": ("The photo is not clear. Please take it again: one leaf, close up, in daylight.",
               "ಫೋಟೋ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ. ಹಗಲು ಬೆಳಕಿನಲ್ಲಿ ಒಂದು ಎಲೆಯ ಹತ್ತಿರದ ಫೋಟೋ ಮತ್ತೆ ತೆಗೆಯಿರಿ.",
               "फोटो साफ़ नहीं है। दिन की रोशनी में एक पत्ती की नज़दीक से फोटो फिर से लें।"),
    "conf": ("Confidence: {c}", "ವಿಶ್ವಾಸ: {c}", "भरोसा: {c}"),
    "high": ("high", "ಹೆಚ್ಚು", "अधिक"), "medium": ("medium", "ಮಧ್ಯಮ", "मध्यम"), "low": ("low", "ಕಡಿಮೆ", "कम"),
    "stress": ("This looks like plant stress, not a disease.", "ಇದು ರೋಗವಲ್ಲ, ಬೆಳೆಯ ಒತ್ತಡದಂತೆ ಕಾಣುತ್ತದೆ.", "यह रोग नहीं, फसल पर तनाव लगता है।"),
    "todo": ("What to do now:", "ಈಗ ಮಾಡಬೇಕಾದದ್ದು:", "अभी क्या करें:"),
    "verify": ("The two look alike. Check carefully and wait for the expert's answer.",
               "ಎರಡೂ ಒಂದೇ ರೀತಿ ಕಾಣುತ್ತವೆ. ಎಚ್ಚರಿಕೆಯಿಂದ ನೋಡಿ, ತಜ್ಞರ ಉತ್ತರಕ್ಕೆ ಕಾಯಿರಿ.",
               "दोनों एक जैसे दिखते हैं। ध्यान से देखें और विशेषज्ञ के जवाब का इंतज़ार करें।"),
    "nospray": ("Do not spray any pesticide until an expert confirms.", "ತಜ್ಞರು ಖಚಿತಪಡಿಸುವವರೆಗೆ ಯಾವುದೇ ಕೀಟನಾಶಕ ಸಿಂಪಡಿಸಬೇಡಿ.",
                "विशेषज्ञ की पुष्टि से पहले कोई कीटनाशक न छिड़कें।"),
    "sent": ("Your report has been sent to an agriculture expert.", "ನಿಮ್ಮ ವರದಿಯನ್ನು ಕೃಷಿ ತಜ್ಞರಿಗೆ ಕಳುಹಿಸಲಾಗಿದೆ.",
             "आपकी रिपोर्ट कृषि विशेषज्ञ को भेज दी गई है।"),
    "weather": ("Weather in the next 3 days favours {p}. Stay alert.", "ಮುಂದಿನ 3 ದಿನಗಳ ಹವಾಮಾನದಿಂದ {p} ಅಪಾಯ ಹೆಚ್ಚಿದೆ. ಎಚ್ಚರವಾಗಿರಿ.",
                "अगले 3 दिनों का मौसम {p} के अनुकूल है। सतर्क रहें।"),
    "nearby": ("{p} has been reported in nearby fields.", "ಹತ್ತಿರದ ಹೊಲಗಳಲ್ಲಿ {p} ವರದಿಯಾಗಿದೆ.", "पास के खेतों में {p} की सूचना मिली है।"),
    "recheck": ("Check the same plants again in {n} days and send a new photo.", "{n} ದಿನಗಳ ನಂತರ ಅದೇ ಗಿಡಗಳನ್ನು ಮತ್ತೆ ಪರೀಕ್ಷಿಸಿ ಹೊಸ ಫೋಟೋ ಕಳುಹಿಸಿ.",
                "{n} दिन बाद उन्हीं पौधों को फिर जाँचें और नई फोटो भेजें।"),
    "confirmed": ("Expert confirmed: {p}", "ತಜ್ಞರಿಂದ ಖಚಿತ: {p}", "विशेषज्ञ द्वारा पुष्टि: {p}"),
    "expert_note": ("Expert's note: {t}", "ತಜ್ಞರ ಸೂಚನೆ: {t}", "विशेषज्ञ की टिप्पणी: {t}"),
    "outbreak": ("WARNING: {p} confirmed near {v} ({km} km from your field). Check your plants today.",
                 "ಎಚ್ಚರಿಕೆ: {v} ಹತ್ತಿರ {p} ಖಚಿತವಾಗಿದೆ (ನಿಮ್ಮ ಹೊಲದಿಂದ {km} ಕಿ.ಮೀ). ಇಂದೇ ನಿಮ್ಮ ಗಿಡಗಳನ್ನು ಪರೀಕ್ಷಿಸಿ.",
                 "चेतावनी: {v} के पास {p} की पुष्टि हुई है (आपके खेत से {km} किमी)। आज ही अपने पौधे जाँचें।"),
    "better": ("Compared with the last check: getting better.", "ಹಿಂದಿನ ಪರೀಕ್ಷೆಗೆ ಹೋಲಿಸಿದರೆ: ಸುಧಾರಿಸುತ್ತಿದೆ.", "पिछली जाँच की तुलना में: सुधार हो रहा है।"),
    "worse": ("Compared with the last check: getting worse.", "ಹಿಂದಿನ ಪರೀಕ್ಷೆಗೆ ಹೋಲಿಸಿದರೆ: ಹೆಚ್ಚಾಗುತ್ತಿದೆ.", "पिछली जाँच की तुलना में: बढ़ रहा है।"),
    "same": ("Compared with the last check: no clear change.", "ಹಿಂದಿನ ಪರೀಕ್ಷೆಗೆ ಹೋಲಿಸಿದರೆ: ಸ್ಪಷ್ಟ ಬದಲಾವಣೆ ಇಲ್ಲ.", "पिछली जाँच की तुलना में: कोई साफ़ बदलाव नहीं।"),
    "recovered": ("Compared with the last check: recovered.", "ಹಿಂದಿನ ಪರೀಕ್ಷೆಗೆ ಹೋಲಿಸಿದರೆ: ಚೇತರಿಸಿಕೊಂಡಿದೆ.", "पिछली जाँच की तुलना में: ठीक हो गया।"),
    "sign": ("- AgriSense crop health", "- ಅಗ್ರಿಸೆನ್ಸ್ ಬೆಳೆ ಆರೋಗ್ಯ", "- एग्रीसेंस फसल स्वास्थ्य"),
}

# English IPM step -> (Kannada, Hindi). Keys match risk.IPM text exactly.
STEP = {
    # late blight
    "Check 20 plants across the plot, especially low, shaded and wet corners. Look under leaves at dawn for white growth.":
        ("ಹೊಲದಾದ್ಯಂತ 20 ಗಿಡಗಳನ್ನು ನೋಡಿ, ವಿಶೇಷವಾಗಿ ತಗ್ಗು, ನೆರಳಿನ ಮತ್ತು ತೇವದ ಮೂಲೆಗಳಲ್ಲಿ. ಬೆಳಿಗ್ಗೆ ಎಲೆಗಳ ಕೆಳಭಾಗದಲ್ಲಿ ಬಿಳಿ ಬೂಷ್ಟು ಇದೆಯೇ ನೋಡಿ.",
         "खेत में 20 पौधे जाँचें, खासकर निचले, छायादार और गीले कोनों में। सुबह पत्तियों के नीचे सफ़ेद फफूंद देखें।"),
    "Remove and bag infected leaves/plants; do not compost them":
        ("ರೋಗ ಬಂದ ಎಲೆ/ಗಿಡಗಳನ್ನು ಕಿತ್ತು ಚೀಲದಲ್ಲಿ ಹಾಕಿ ನಾಶಮಾಡಿ; ಗೊಬ್ಬರದ ಗುಂಡಿಗೆ ಹಾಕಬೇಡಿ", "संक्रमित पत्तियाँ/पौधे निकालकर थैले में बंद करें; खाद के गड्ढे में न डालें"),
    "Stop overhead irrigation; water at the base in the morning":
        ("ಮೇಲಿಂದ ನೀರು ಹಾಯಿಸುವುದನ್ನು ನಿಲ್ಲಿಸಿ; ಬೆಳಿಗ್ಗೆ ಬುಡಕ್ಕೆ ಮಾತ್ರ ನೀರು ಕೊಡಿ", "ऊपर से सिंचाई बंद करें; सुबह केवल जड़ में पानी दें"),
    "Stake and prune lower leaves for airflow":
        ("ಗಾಳಿ ಸಂಚಾರಕ್ಕಾಗಿ ಗಿಡಗಳಿಗೆ ಕೋಲು ಕಟ್ಟಿ, ಕೆಳಗಿನ ಎಲೆಗಳನ್ನು ಕತ್ತರಿಸಿ", "हवा के लिए पौधों को सहारा दें और निचली पत्तियाँ काटें"),
    "Spreads within days in cool wet weather: get an agronomist/KVK to confirm today before any spray decision.":
        ("ತಂಪು ಮತ್ತು ತೇವದ ಹವಾಮಾನದಲ್ಲಿ ಕೆಲವೇ ದಿನಗಳಲ್ಲಿ ಹರಡುತ್ತದೆ: ಸಿಂಪಡಣೆಯ ಮೊದಲು ಇಂದೇ ಕೃಷಿ ತಜ್ಞರು/KVK ಯಿಂದ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.",
         "ठंडे और नम मौसम में यह कुछ ही दिनों में फैलता है: छिड़काव से पहले आज ही कृषि विशेषज्ञ/KVK से पुष्टि कराएँ।"),
    # early blight
    "Inspect the lowest three leaf layers on 20 plants; count plants with ringed spots.":
        ("20 ಗಿಡಗಳ ಕೆಳಗಿನ ಮೂರು ಹಂತದ ಎಲೆಗಳನ್ನು ನೋಡಿ; ಉಂಗುರದಂತಹ ಚುಕ್ಕೆ ಇರುವ ಗಿಡಗಳನ್ನು ಎಣಿಸಿ.", "20 पौधों की नीचे की तीन परतों की पत्तियाँ देखें; छल्लेदार धब्बों वाले पौधे गिनें।"),
    "Remove spotted lower leaves": ("ಚುಕ್ಕೆ ಇರುವ ಕೆಳಗಿನ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ", "धब्बेदार निचली पत्तियाँ हटा दें"),
    "Mulch to stop soil splash": ("ಮಣ್ಣು ಎಲೆಗಳಿಗೆ ಸಿಡಿಯದಂತೆ ಹೊದಿಕೆ (ಮಲ್ಚ್) ಹಾಕಿ", "मिट्टी के छींटे रोकने के लिए मल्च बिछाएँ"),
    "Keep foliage dry; widen spacing": ("ಎಲೆಗಳನ್ನು ಒಣಗಿರುವಂತೆ ನೋಡಿಕೊಳ್ಳಿ; ಗಿಡಗಳ ನಡುವೆ ಅಂತರ ಹೆಚ್ಚಿಸಿ", "पत्तियाँ सूखी रखें; पौधों में दूरी बढ़ाएँ"),
    "Rotate away from tomato/potato next season": ("ಮುಂದಿನ ಹಂಗಾಮಿನಲ್ಲಿ ಟೊಮೆಟೊ/ಆಲೂಗಡ್ಡೆ ಬದಲು ಬೇರೆ ಬೆಳೆ ಬೆಳೆಯಿರಿ", "अगले मौसम में टमाटर/आलू की जगह दूसरी फसल लें"),
    "If more than 10% of plants show spots, ask an agronomist which control is approved locally.":
        ("10% ಕ್ಕಿಂತ ಹೆಚ್ಚು ಗಿಡಗಳಲ್ಲಿ ಚುಕ್ಕೆ ಇದ್ದರೆ, ಸ್ಥಳೀಯವಾಗಿ ಅನುಮೋದಿತ ನಿಯಂತ್ರಣದ ಬಗ್ಗೆ ಕೃಷಿ ತಜ್ಞರನ್ನು ಕೇಳಿ.",
         "अगर 10% से ज़्यादा पौधों पर धब्बे हों, तो कृषि विशेषज्ञ से पूछें कि कौन सा उपाय मान्य है।"),
    # septoria
    "Look for many tiny spots with black dots on lower leaves (hand lens).":
        ("ಕೆಳಗಿನ ಎಲೆಗಳಲ್ಲಿ ಕಪ್ಪು ಬಿಂದುಗಳಿರುವ ಅನೇಕ ಸಣ್ಣ ಚುಕ್ಕೆಗಳನ್ನು ಭೂತಗನ್ನಡಿಯಿಂದ ನೋಡಿ.", "निचली पत्तियों पर काले बिंदुओं वाले कई छोटे धब्बे लेंस से देखें।"),
    "Remove infected lower leaves": ("ರೋಗ ಬಂದ ಕೆಳಗಿನ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ", "संक्रमित निचली पत्तियाँ हटाएँ"),
    "Mulch; avoid working in wet plants": ("ಹೊದಿಕೆ ಹಾಕಿ; ಗಿಡಗಳು ಒದ್ದೆಯಾಗಿರುವಾಗ ಕೆಲಸ ಮಾಡಬೇಡಿ", "मल्च बिछाएँ; गीले पौधों में काम न करें"),
    "Clear crop debris after harvest": ("ಕೊಯ್ಲಿನ ನಂತರ ಬೆಳೆ ಉಳಿಕೆಗಳನ್ನು ತೆಗೆದು ಹಾಕಿ", "कटाई के बाद फसल के अवशेष हटा दें"),
    "Confirm with an expert before any chemical control.":
        ("ಯಾವುದೇ ರಾಸಾಯನಿಕ ನಿಯಂತ್ರಣದ ಮೊದಲು ತಜ್ಞರಿಂದ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.", "किसी भी रासायनिक उपाय से पहले विशेषज्ञ से पुष्टि करें।"),
    # bacterial spot
    "Check leaves and young fruit for small greasy dark spots after rain.":
        ("ಮಳೆಯ ನಂತರ ಎಲೆ ಮತ್ತು ಎಳೆಯ ಕಾಯಿಗಳಲ್ಲಿ ಸಣ್ಣ ಜಿಡ್ಡಿನ ಕಪ್ಪು ಚುಕ್ಕೆಗಳನ್ನು ನೋಡಿ.", "बारिश के बाद पत्तियों और छोटे फलों पर छोटे चिकने काले धब्बे देखें।"),
    "Avoid overhead irrigation and handling wet plants": ("ಮೇಲಿಂದ ನೀರು ಹಾಯಿಸಬೇಡಿ, ಒದ್ದೆ ಗಿಡಗಳನ್ನು ಮುಟ್ಟಬೇಡಿ", "ऊपर से सिंचाई न करें और गीले पौधों को न छुएँ"),
    "Disinfect tools": ("ಉಪಕರಣಗಳನ್ನು ಸೋಂಕುರಹಿತಗೊಳಿಸಿ", "औज़ारों को कीटाणुरहित करें"),
    "Use certified disease-free seed/transplants next time": ("ಮುಂದಿನ ಬಾರಿ ಪ್ರಮಾಣಿತ ರೋಗರಹಿತ ಬೀಜ/ಸಸಿಗಳನ್ನು ಬಳಸಿ", "अगली बार प्रमाणित रोगमुक्त बीज/पौध लगाएँ"),
    "Bacterial diseases need lab or expert confirmation; ask your KVK before treating.":
        ("ಬ್ಯಾಕ್ಟೀರಿಯಾ ರೋಗಕ್ಕೆ ಪ್ರಯೋಗಾಲಯ ಅಥವಾ ತಜ್ಞರ ದೃಢೀಕರಣ ಬೇಕು; ಚಿಕಿತ್ಸೆಗೆ ಮೊದಲು KVK ಯನ್ನು ಕೇಳಿ.", "जीवाणु रोग की पुष्टि लैब या विशेषज्ञ से ज़रूरी है; इलाज से पहले KVK से पूछें।"),
    # target spot
    "Check leaves and fruit for lesions with pale centres and rings.":
        ("ಎಲೆ ಮತ್ತು ಕಾಯಿಗಳಲ್ಲಿ ಮಸುಕಾದ ಮಧ್ಯಭಾಗ ಮತ್ತು ಉಂಗುರವಿರುವ ಕಲೆಗಳನ್ನು ನೋಡಿ.", "पत्तियों और फलों पर हल्के बीच वाले छल्लेदार धब्बे देखें।"),
    "Prune for airflow": ("ಗಾಳಿ ಸಂಚಾರಕ್ಕಾಗಿ ಸವರಿ", "हवा के लिए छँटाई करें"),
    "Remove infected leaves": ("ರೋಗ ಬಂದ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ", "संक्रमित पत्तियाँ हटाएँ"),
    "Avoid long leaf wetness (morning irrigation)": ("ಎಲೆಗಳು ಹೆಚ್ಚು ಸಮಯ ಒದ್ದೆಯಾಗಿರದಂತೆ ಬೆಳಿಗ್ಗೆ ನೀರು ಕೊಡಿ", "पत्तियाँ देर तक गीली न रहें, इसलिए सुबह सिंचाई करें"),
    # leaf mold
    "Turn leaves over: olive-green velvet under yellow patches.":
        ("ಎಲೆಗಳನ್ನು ತಿರುಗಿಸಿ ನೋಡಿ: ಹಳದಿ ಕಲೆಗಳ ಕೆಳಗೆ ಹಸಿರು-ಕಂದು ಮೆತ್ತನೆಯ ಬೂಷ್ಟು.", "पत्तियाँ पलटकर देखें: पीले धब्बों के नीचे जैतूनी-हरी मखमली फफूंद।"),
    "Ventilate (open polyhouse sides), keep RH below 85%":
        ("ಗಾಳಿಯಾಡಲು ಪಾಲಿಹೌಸ್ ಬದಿಗಳನ್ನು ತೆರೆಯಿರಿ; ತೇವಾಂಶ 85% ಕ್ಕಿಂತ ಕಡಿಮೆ ಇರಲಿ", "हवा के लिए पॉलीहाउस के किनारे खोलें; नमी 85% से कम रखें"),
    "Remove affected leaves": ("ಬಾಧಿತ ಎಲೆಗಳನ್ನು ತೆಗೆಯಿರಿ", "प्रभावित पत्तियाँ हटाएँ"),
    "Space plants wider": ("ಗಿಡಗಳ ನಡುವೆ ಹೆಚ್ಚು ಅಂತರ ಕೊಡಿ", "पौधों में ज़्यादा दूरी रखें"),
    "Usually controlled by ventilation; ask an expert if it keeps spreading.":
        ("ಸಾಮಾನ್ಯವಾಗಿ ಗಾಳಿಯಾಡುವಿಕೆಯಿಂದ ನಿಯಂತ್ರಣವಾಗುತ್ತದೆ; ಹರಡುತ್ತಲೇ ಇದ್ದರೆ ತಜ್ಞರನ್ನು ಕೇಳಿ.", "आमतौर पर हवा के आने-जाने से काबू होता है; फैलता रहे तो विशेषज्ञ से पूछें।"),
    # spider mites
    "Tap leaves over white paper and look for moving dots; check undersides with a hand lens.":
        ("ಬಿಳಿ ಕಾಗದದ ಮೇಲೆ ಎಲೆಗಳನ್ನು ತಟ್ಟಿ ಚಲಿಸುವ ಚುಕ್ಕೆಗಳನ್ನು ನೋಡಿ; ಎಲೆಯ ಕೆಳಭಾಗವನ್ನು ಭೂತಗನ್ನಡಿಯಿಂದ ಪರೀಕ್ಷಿಸಿ.",
         "सफ़ेद काग़ज़ पर पत्तियाँ झाड़ें और चलते बिंदु देखें; पत्ती के नीचे लेंस से जाँचें।"),
    "Spray plants with plain water to knock mites off": ("ನುಸಿಗಳನ್ನು ಉದುರಿಸಲು ಗಿಡಗಳಿಗೆ ಸಾದಾ ನೀರನ್ನು ಸಿಂಪಡಿಸಿ", "माइट गिराने के लिए पौधों पर सादा पानी छिड़कें"),
    "Avoid drought stress; irrigate regularly": ("ಒಣ ಒತ್ತಡ ತಪ್ಪಿಸಿ; ನಿಯಮಿತವಾಗಿ ನೀರು ಕೊಡಿ", "सूखे से बचाएँ; नियमित सिंचाई करें"),
    "Encourage predatory mites; avoid broad-spectrum sprays that kill them":
        ("ಪರಭಕ್ಷಕ ನುಸಿಗಳನ್ನು ಉಳಿಸಿ; ಅವುಗಳನ್ನು ಕೊಲ್ಲುವ ವಿಶಾಲ ವ್ಯಾಪ್ತಿಯ ಸಿಂಪಡಣೆ ಬೇಡ", "शिकारी माइट को बचाएँ; उन्हें मारने वाले व्यापक छिड़काव से बचें"),
    "If bronzing spreads, ask an agronomist about approved bio-options such as neem-based products.":
        ("ಕಂಚಿನ ಬಣ್ಣ ಹರಡುತ್ತಿದ್ದರೆ, ಬೇವು ಆಧಾರಿತ ಉತ್ಪನ್ನಗಳಂತಹ ಅನುಮೋದಿತ ಜೈವಿಕ ಆಯ್ಕೆಗಳ ಬಗ್ಗೆ ಕೃಷಿ ತಜ್ಞರನ್ನು ಕೇಳಿ.",
         "अगर पत्तियों का कांस्य रंग फैल रहा हो, तो नीम-आधारित जैसे मान्य जैविक उपायों के बारे में विशेषज्ञ से पूछें।"),
    # leaf curl virus
    "Count whiteflies on 20 plants (yellow sticky traps) and mark plants with curled yellow leaves.":
        ("20 ಗಿಡಗಳಲ್ಲಿ ಬಿಳಿನೊಣಗಳನ್ನು ಎಣಿಸಿ (ಹಳದಿ ಅಂಟು ಬಲೆ) ಮತ್ತು ಹಳದಿ ಮುದುಡಿದ ಎಲೆಗಳಿರುವ ಗಿಡಗಳನ್ನು ಗುರುತಿಸಿ.",
         "20 पौधों पर सफ़ेद मक्खियाँ गिनें (पीले चिपचिपे ट्रैप) और मुड़ी पीली पत्तियों वाले पौधे चिह्नित करें।"),
    "Uproot and destroy infected plants early": ("ರೋಗ ಬಂದ ಗಿಡಗಳನ್ನು ಬೇಗನೆ ಕಿತ್ತು ನಾಶಮಾಡಿ", "संक्रमित पौधे जल्दी उखाड़कर नष्ट करें"),
    "Yellow sticky traps for whiteflies": ("ಬಿಳಿನೊಣಗಳಿಗೆ ಹಳದಿ ಅಂಟು ಬಲೆಗಳನ್ನು ಇಡಿ", "सफ़ेद मक्खियों के लिए पीले चिपचिपे ट्रैप लगाएँ"),
    "Remove weed hosts around the field": ("ಹೊಲದ ಸುತ್ತಲಿನ ಕಳೆ ಗಿಡಗಳನ್ನು ತೆಗೆಯಿರಿ", "खेत के आसपास के खरपतवार हटाएँ"),
    "Use resistant varieties and insect-net nurseries next season":
        ("ಮುಂದಿನ ಹಂಗಾಮಿನಲ್ಲಿ ನಿರೋಧಕ ತಳಿಗಳು ಮತ್ತು ಕೀಟ ಬಲೆಯ ನರ್ಸರಿ ಬಳಸಿ", "अगले मौसम में प्रतिरोधी किस्में और कीट-जाली वाली नर्सरी अपनाएँ"),
    "Viruses have no cure: get an expert to confirm and advise on whitefly management.":
        ("ವೈರಸ್ ರೋಗಕ್ಕೆ ಚಿಕಿತ್ಸೆ ಇಲ್ಲ: ತಜ್ಞರಿಂದ ಖಚಿತಪಡಿಸಿ, ಬಿಳಿನೊಣ ನಿರ್ವಹಣೆಯ ಸಲಹೆ ಪಡೆಯಿರಿ.", "वायरस का कोई इलाज नहीं: विशेषज्ञ से पुष्टि कराएँ और सफ़ेद मक्खी प्रबंधन की सलाह लें।"),
    # mosaic
    "Mark plants with mottled or distorted leaves; check if they cluster along work rows.":
        ("ಚಿತ್ತಾರದ ಅಥವಾ ವಿಕೃತ ಎಲೆಗಳಿರುವ ಗಿಡಗಳನ್ನು ಗುರುತಿಸಿ; ಅವು ಕೆಲಸದ ಸಾಲುಗಳಲ್ಲಿ ಗುಂಪಾಗಿವೆಯೇ ನೋಡಿ.",
         "चितकबरी या टेढ़ी पत्तियों वाले पौधे चिह्नित करें; देखें कि क्या वे काम की कतारों में साथ-साथ हैं।"),
    "Remove infected plants": ("ರೋಗ ಬಂದ ಗಿಡಗಳನ್ನು ತೆಗೆಯಿರಿ", "संक्रमित पौधे हटाएँ"),
    "Wash hands and disinfect tools between plants": ("ಗಿಡದಿಂದ ಗಿಡಕ್ಕೆ ಹೋಗುವಾಗ ಕೈ ತೊಳೆಯಿರಿ, ಉಪಕರಣಗಳನ್ನು ಸೋಂಕುರಹಿತಗೊಳಿಸಿ", "एक पौधे से दूसरे पर जाते समय हाथ धोएँ और औज़ार कीटाणुरहित करें"),
    "No smoking/tobacco handling near plants": ("ಗಿಡಗಳ ಹತ್ತಿರ ಧೂಮಪಾನ/ತಂಬಾಕು ಬಳಕೆ ಬೇಡ", "पौधों के पास धूम्रपान/तंबाकू का प्रयोग न करें"),
    "Resistant varieties next season": ("ಮುಂದಿನ ಹಂಗಾಮಿನಲ್ಲಿ ನಿರೋಧಕ ತಳಿಗಳನ್ನು ಬಳಸಿ", "अगले मौसम में प्रतिरोधी किस्में लगाएँ"),
    "Confirm with an expert; there is no chemical cure.": ("ತಜ್ಞರಿಂದ ಖಚಿತಪಡಿಸಿ; ಇದಕ್ಕೆ ರಾಸಾಯನಿಕ ಚಿಕಿತ್ಸೆ ಇಲ್ಲ.", "विशेषज्ञ से पुष्टि करें; इसका कोई रासायनिक इलाज नहीं है।"),
    # healthy
    "Keep weekly scouting: 20 random plants, both leaf sides.": ("ಪ್ರತಿ ವಾರ 20 ಗಿಡಗಳ ಎಲೆಯ ಎರಡೂ ಬದಿ ಪರೀಕ್ಷಿಸುತ್ತಿರಿ.", "हर हफ़्ते 20 पौधों की पत्तियों के दोनों तरफ़ जाँच करते रहें।"),
    "Maintain good spacing, drip/basal irrigation and field hygiene":
        ("ಸರಿಯಾದ ಅಂತರ, ಹನಿ/ಬುಡ ನೀರಾವರಿ ಮತ್ತು ಹೊಲದ ಸ್ವಚ್ಛತೆ ಕಾಪಾಡಿ", "सही दूरी, ड्रिप/जड़ सिंचाई और खेत की सफ़ाई बनाए रखें"),
    # abiotic
    "Check soil moisture at root depth (10-15 cm) in several spots.":
        ("ಹಲವು ಕಡೆ ಬೇರಿನ ಆಳದಲ್ಲಿ (10-15 ಸೆಂ.ಮೀ) ಮಣ್ಣಿನ ತೇವಾಂಶ ಪರೀಕ್ಷಿಸಿ.", "कई जगह जड़ की गहराई (10-15 सेमी) पर मिट्टी की नमी जाँचें।"),
    "Irrigate early morning or evening": ("ಬೆಳಿಗ್ಗೆ ಬೇಗ ಅಥವಾ ಸಂಜೆ ನೀರು ಕೊಡಿ", "सुबह जल्दी या शाम को सिंचाई करें"),
    "Mulch to keep moisture": ("ತೇವಾಂಶ ಉಳಿಸಲು ಹೊದಿಕೆ ಹಾಕಿ", "नमी बचाने के लिए मल्च बिछाएँ"),
    "Check drip lines for blockages": ("ಹನಿ ನೀರಾವರಿ ಕೊಳವೆಗಳು ಕಟ್ಟಿಕೊಂಡಿವೆಯೇ ಪರೀಕ್ಷಿಸಿ", "ड्रिप लाइन में रुकावट जाँचें"),
    "Check for flower drop and sun-scald on fruit.": ("ಹೂ ಉದುರುವಿಕೆ ಮತ್ತು ಕಾಯಿಗಳ ಮೇಲೆ ಬಿಸಿಲು ಸುಟ್ಟ ಗುರುತು ನೋಡಿ.", "फूल झड़ना और फलों पर धूप से झुलसन देखें।"),
    "Irrigate in the cool part of the day": ("ದಿನದ ತಂಪಾದ ಸಮಯದಲ್ಲಿ ನೀರು ಕೊಡಿ", "दिन के ठंडे समय में सिंचाई करें"),
    "Shade net during peak heat if possible": ("ಸಾಧ್ಯವಾದರೆ ಹೆಚ್ಚು ಬಿಸಿಲಿನ ಸಮಯದಲ್ಲಿ ನೆರಳು ಬಲೆ ಬಳಸಿ", "हो सके तो तेज़ गर्मी में शेड नेट लगाएँ"),
    "Mulch to cool roots": ("ಬೇರುಗಳನ್ನು ತಂಪಾಗಿಡಲು ಹೊದಿಕೆ ಹಾಕಿ", "जड़ों को ठंडा रखने के लिए मल्च बिछाएँ"),
    "Look for standing water and yellowing/wilting near low spots.":
        ("ತಗ್ಗು ಜಾಗಗಳಲ್ಲಿ ನಿಂತ ನೀರು ಮತ್ತು ಹಳದಿ/ಬಾಡುವಿಕೆ ನೋಡಿ.", "निचले स्थानों पर रुका पानी और पीलापन/मुरझाना देखें।"),
    "Open drainage channels": ("ನೀರು ಹರಿಯಲು ಕಾಲುವೆ ತೆರೆಯಿರಿ", "जल निकासी की नालियाँ खोलें"),
    "Stop irrigation until the topsoil dries": ("ಮೇಲ್ಮಣ್ಣು ಒಣಗುವವರೆಗೆ ನೀರು ನಿಲ್ಲಿಸಿ", "ऊपरी मिट्टी सूखने तक सिंचाई रोकें"),
    "Raise beds next season": ("ಮುಂದಿನ ಹಂಗಾಮಿನಲ್ಲಿ ಎತ್ತರಿಸಿದ ಮಡಿಗಳನ್ನು ಮಾಡಿ", "अगले मौसम में उठी हुई क्यारियाँ बनाएँ"),
    "Note which leaves yellow first (old leaves: N or K; new leaves: Fe or S).":
        ("ಯಾವ ಎಲೆಗಳು ಮೊದಲು ಹಳದಿಯಾಗುತ್ತವೆ ಎಂದು ಗಮನಿಸಿ (ಹಳೆಯ ಎಲೆ: ಸಾರಜನಕ/ಪೊಟ್ಯಾಷ್; ಹೊಸ ಎಲೆ: ಕಬ್ಬಿಣ/ಗಂಧಕ).",
         "देखें कौन सी पत्तियाँ पहले पीली होती हैं (पुरानी: नाइट्रोजन/पोटाश; नई: आयरन/सल्फ़र)।"),
    "Get a soil test (Soil Health Card) before adding fertiliser":
        ("ಗೊಬ್ಬರ ಹಾಕುವ ಮೊದಲು ಮಣ್ಣು ಪರೀಕ್ಷೆ (ಮಣ್ಣು ಆರೋಗ್ಯ ಚೀಟಿ) ಮಾಡಿಸಿ", "खाद डालने से पहले मिट्टी जाँच (मृदा स्वास्थ्य कार्ड) कराएँ"),
    "Add compost/organic matter": ("ಕಾಂಪೋಸ್ಟ್/ಸಾವಯವ ಗೊಬ್ಬರ ಸೇರಿಸಿ", "कंपोस्ट/जैविक खाद डालें"),
    "Ask an agronomist to read the soil test and advise the dose.":
        ("ಮಣ್ಣು ಪರೀಕ್ಷೆ ವರದಿ ನೋಡಿ ಪ್ರಮಾಣ ತಿಳಿಸಲು ಕೃಷಿ ತಜ್ಞರನ್ನು ಕೇಳಿ.", "मिट्टी जाँच रिपोर्ट देखकर मात्रा बताने के लिए कृषि विशेषज्ञ से पूछें।"),
}

_IX = {"en": 0, "kn": 1, "hi": 2}


def t(key: str, lang: str, **kw) -> str:
    row = PHRASE[key]
    return row[_IX.get(lang, 0)].format(**kw)


def problem(name: str | None, lang: str) -> str:
    if not name:
        return ""
    if lang == "en" or name not in PROBLEM:
        return name
    return PROBLEM[name][_IX[lang] - 1]


def step(text: str, lang: str) -> str:
    if lang == "en" or text not in STEP:
        return text
    return STEP[text][_IX[lang] - 1]


def advisory(res: dict, lang: str = "en", plot: dict | None = None, review: dict | None = None,
             progress: dict | None = None) -> str:
    """Short farmer message for WhatsApp / Telegram / read-aloud, built from the engine's result."""
    from .risk import IPM
    lang = lang if lang in LANGS else "en"
    L = []
    owner = (plot or {}).get("owner")
    L.append(t("greet", lang, name=owner) if owner else t("greet0", lang))
    if plot and plot.get("name"):
        L.append(t("plot", lang, plot=f"{plot['name']}" + (f", {plot['village']}" if plot.get("village") else "")))
    label = res.get("label")
    if review and review.get("status") in ("confirmed", "corrected") and review.get("expert_label"):
        label = review["expert_label"]
        L.append("✅ " + t("confirmed", lang, p=problem(label, lang)))
        if review.get("expert_note"):
            L.append(t("expert_note", lang, t=review["expert_note"]))
    elif res.get("decision") == "retake":
        L.append("📷 " + t("retake", lang))
        return "\n".join(L + [t("sign", lang)])
    elif label == "Healthy":
        L.append("✅ " + t("healthy", lang))
    elif res.get("decision") == "uncertain":
        alt = (res.get("alternative") or {}).get("label")
        L.append("❔ " + (t("unsure", lang, a=problem(label, lang), b=problem(alt, lang)) if alt else t("unsure1", lang, a=problem(label, lang))))
    else:
        L.append("⚠️ " + t("likely", lang, p=problem(label, lang)))
        L.append(t("conf", lang, c=t(res.get("confidence", "low"), lang)))
        if res.get("stress_type") == "abiotic":
            L.append(t("stress", lang))
    if progress and progress.get("status") in ("better", "worse", "same", "recovered"):
        L.append({"better": "📉 ", "worse": "📈 ", "same": "➖ ", "recovered": "🌱 "}[progress["status"]] + t(progress["status"], lang))
    ipm = IPM.get(label, {})
    steps = []
    if res.get("decision") == "uncertain" and res.get("alternative"):
        steps.append(t("verify", lang))
    if ipm.get("scout"):
        steps.append(step(ipm["scout"], lang))
    steps += [step(c, lang) for c in ipm.get("cultural", [])[:2]]
    if steps:
        L.append("")
        L.append(t("todo", lang))
        L += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
    disease = label not in (None, "Healthy") and res.get("stress_type") != "abiotic"
    if disease:
        L.append("🚫 " + t("nospray", lang))
    if res.get("needs_expert") and not review:
        L.append("👩‍🔬 " + t("sent", lang))
    fc = [f for f in (res.get("forecast") or []) if f.get("next", 0) >= 0.5 and f.get("name") != label]
    if fc:
        L.append("🌦 " + t("weather", lang, p=problem(fc[0]["name"], lang)))
    nb = res.get("nearby") or {}
    if nb:
        L.append("📍 " + t("nearby", lang, p=problem(max(nb, key=nb.get), lang)))
    if label != "Healthy":
        L.append("📅 " + t("recheck", lang, n=res.get("followup_days", 3)))
    L.append(t("sign", lang))
    return "\n".join(L)
