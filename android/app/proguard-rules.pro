# Keep the methods the web page calls through window.AgriApp
-keepclassmembers class com.agrisense.fieldlab.WebBridge {
    @android.webkit.JavascriptInterface <methods>;
}
-keepattributes JavascriptInterface
