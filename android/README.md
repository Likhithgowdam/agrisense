# AgriSense for Android

A small native app around the AgriSense dashboard. The screens come from the AgriSense server
(`server/app.py`), so the app always matches the web version; the phone adds what a web page
cannot do well:

| On the phone | How |
|---|---|
| Leaf photos | "Take photo" opens the camera app; "Drop a leaf photo" offers gallery or camera |
| Where I am now (scouting route, new plots) | Phone location, asked for only when used |
| Listen (Kannada, Hindi, English) | The phone's text-to-speech |
| Copy, Share | Clipboard and the Android share sheet |
| Google Maps, WhatsApp, Telegram links | Open in their own apps |
| Labelled-data exports | Saved to Downloads |
| Back | Closes a sheet, then returns to the start view, then leaves the app |

The interface follows Android's Material 3 structure when it runs inside the app: a top app bar with
the screen title, a navigation bar with five destinations (Check, Map, Review, Field, More), a
navigation rail on tablets, a bottom sheet for the other screens, snackbars, 48 dp touch targets,
edge-to-edge layout with system-bar insets, light and dark themes, and the phone's font size.

## Build the APK

1. Open the `android` folder in Android Studio (File > Open) and let Gradle sync.
2. Build > Build App Bundle(s) / APK(s) > Build APK(s).
   The file is `app/build/outputs/apk/debug/app-debug.apk`.
   For a smaller, optimised file use the **release** build variant: it is signed with the debug key
   so it installs for the demo; make your own key before publishing to the Play Store.
3. Copy the APK to the phone and open it (allow "Install unknown apps" for the file manager once).

## Connect it to the server

On the laptop:

```bash
python server/app.py --host 0.0.0.0
```

Put the phone on the same Wi-Fi. On first launch the app asks for the server address, for example
`192.168.1.5:8000` (the laptop's Wi-Fi address; `ipconfig` on Windows shows it). A hosted copy of
the server (https) works too. Change it later under **More > Server address**.

If Windows asks whether Python may use the network, allow **Private networks**.
