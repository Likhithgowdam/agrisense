package com.agrisense.fieldlab

import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.View
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.FileProvider
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.updatePadding
import com.google.android.material.button.MaterialButton
import com.google.android.material.progressindicator.LinearProgressIndicator
import java.io.File

/**
 * AgriSense on Android: the dashboard runs in a WebView, and the phone supplies what a web page cannot do well:
 * camera photos, location, text-to-speech in Kannada/Hindi, copy and share, downloads, system Back and window insets.
 */
class MainActivity : AppCompatActivity() {

    lateinit var web: WebView
        private set
    private lateinit var progress: LinearProgressIndicator
    private lateinit var offline: View
    private lateinit var bridge: WebBridge
    private var server: String = ""
    private var insetsCss = ""
    private var pageOk = true

    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var cameraUri: Uri? = null

    private val pickPhoto = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
        val cb = fileCallback ?: return@registerForActivityResult
        fileCallback = null
        var uris: Array<Uri>? = null
        if (res.resultCode == RESULT_OK) {
            val data = res.data
            uris = when {
                data?.clipData != null -> Array(data.clipData!!.itemCount) { data.clipData!!.getItemAt(it).uri }
                data?.data != null -> arrayOf(data.data!!)
                cameraUri != null && cameraFileHasPhoto() -> arrayOf(cameraUri!!)
                else -> null
            }
        }
        cb.onReceiveValue(uris)
    }
    private var cameraFile: File? = null
    private fun cameraFileHasPhoto() = (cameraFile?.length() ?: 0L) > 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)

        server = Prefs.server(this)            // the online server unless a laptop address was set
        setContentView(R.layout.activity_main)
        web = findViewById(R.id.web)
        progress = findViewById(R.id.progress)
        offline = findViewById(R.id.offline)
        bridge = WebBridge(this)

        setUpWebView()
        setUpInsets()
        setUpBack()

        findViewById<MaterialButton>(R.id.retry).setOnClickListener { reload() }
        findViewById<MaterialButton>(R.id.changeServer).setOnClickListener { openSettings() }

        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) web.loadUrl(server)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setUpWebView() {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        with(web.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true                       // theme choice, filters and drafts are kept in localStorage
            cacheMode = WebSettings.LOAD_DEFAULT
            mediaPlaybackRequiresUserGesture = true
            allowFileAccess = false
            allowContentAccess = true
            setGeolocationEnabled(false)                   // location comes through the bridge (works on plain http too)
            textZoom = (resources.configuration.fontScale * 100).toInt()   // follow the phone's font size
            userAgentString = "$userAgentString AgriSenseApp/${BuildConfig.VERSION_NAME}"
        }
        web.addJavascriptInterface(bridge, "AgriApp")
        CookieManager.getInstance().setAcceptCookie(true)

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                val sameServer = url.scheme in listOf("http", "https") && url.host == Uri.parse(server).host && url.port == Uri.parse(server).port
                if (sameServer) return false
                openExternal(url)                           // Google Maps, WhatsApp, Telegram, sources: their own apps
                return true
            }

            override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
                pageOk = true
                progress.visibility = View.VISIBLE
            }

            override fun onPageFinished(view: WebView, url: String?) {
                progress.visibility = View.GONE
                if (pageOk) { offline.visibility = View.GONE; pushInsets() }
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) showOffline()
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView, newProgress: Int) {
                progress.setProgressCompat(newProgress, true)
                if (newProgress >= 100) progress.visibility = View.GONE
            }

            // <input type=file>: "Take photo" opens the camera, "Drop a leaf photo" offers gallery or camera
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: WebChromeClient.FileChooserParams): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                val camera = cameraIntent()
                val intent = if (params.isCaptureEnabled && camera != null) camera
                else Intent.createChooser(params.createIntent(), getString(R.string.choose_photo)).apply {
                    if (camera != null) putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(camera))
                }
                return try { pickPhoto.launch(intent); true } catch (e: ActivityNotFoundException) {
                    fileCallback = null; callback.onReceiveValue(null); false
                }
            }
        }

        web.setDownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            val name = URLUtil.guessFileName(url, contentDisposition, mimeType)
            val req = DownloadManager.Request(Uri.parse(url))
                .setMimeType(mimeType)
                .addRequestHeader("User-Agent", userAgent)
                .addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url) ?: "")
                .setTitle(name)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .apply {
                    // Android 10+: the public Downloads folder needs no permission; older phones keep it in the app's folder
                    if (android.os.Build.VERSION.SDK_INT >= 29) setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
                    else setDestinationInExternalFilesDir(this@MainActivity, Environment.DIRECTORY_DOWNLOADS, name)
                }
            getSystemService(DownloadManager::class.java).enqueue(req)
            Toast.makeText(this, getString(R.string.downloading, name), Toast.LENGTH_SHORT).show()
        }
    }

    private fun cameraIntent(): Intent? {
        val dir = File(cacheDir, "photos").apply { mkdirs() }
        val file = File.createTempFile("leaf_", ".jpg", dir)
        cameraFile = file
        cameraUri = FileProvider.getUriForFile(this, "$packageName.files", file)
        val i = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
            .putExtra(MediaStore.EXTRA_OUTPUT, cameraUri)
            .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        return if (i.resolveActivity(packageManager) != null) i else null
    }

    /** Edge to edge: the page draws behind the status and navigation bars and pads itself with these insets (CSS px = dp). */
    private fun setUpInsets() {
        val root = findViewById<View>(R.id.root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { _, insets ->
            val d = resources.displayMetrics.density
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            val imeOpen = ime.bottom > 0
            web.updatePadding(bottom = if (imeOpen) ime.bottom else 0)     // keep the focused field above the keyboard
            insetsCss = "var s=document.documentElement.style;" +
                "s.setProperty('--inset-top','${bars.top / d}px');" +
                "s.setProperty('--inset-bottom','${if (imeOpen) 0f else bars.bottom / d}px');" +
                "s.setProperty('--inset-left','${bars.left / d}px');" +
                "s.setProperty('--inset-right','${bars.right / d}px');"
            pushInsets()
            WindowInsetsCompat.CONSUMED
        }
    }

    private fun pushInsets() { if (insetsCss.isNotEmpty()) web.evaluateJavascript(insetsCss, null) }

    /** Back: the page first (close a sheet, step back through views, return to the start view), then leave the app. */
    private fun setUpBack() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (offline.visibility == View.VISIBLE) { leave(); return }
                web.evaluateJavascript("window.AgriShell ? AgriShell.back() : false") { handled ->
                    if (handled == "true") return@evaluateJavascript
                    if (web.canGoBack()) web.goBack() else leave()
                }
            }
            private fun leave() { isEnabled = false; onBackPressedDispatcher.onBackPressed(); isEnabled = true }
        })
    }

    fun setStatusBarForTheme(dark: Boolean) {
        val c = WindowCompat.getInsetsController(window, window.decorView)
        c.isAppearanceLightStatusBars = !dark
        c.isAppearanceLightNavigationBars = !dark
    }

    fun openSettings() { startActivity(Intent(this, SetupActivity::class.java)) }

    fun openExternal(uri: Uri) {
        try { startActivity(Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE)) }
        catch (e: ActivityNotFoundException) { Toast.makeText(this, R.string.no_app, Toast.LENGTH_SHORT).show() }
    }

    private fun showOffline() {
        pageOk = false
        progress.visibility = View.GONE
        findViewById<TextView>(R.id.offlineBody).text = getString(R.string.offline_body, server)
        offline.visibility = View.VISIBLE
    }

    private fun reload() { offline.visibility = View.GONE; web.loadUrl(server) }

    override fun onResume() {
        super.onResume()
        web.onResume()
        val now = Prefs.server(this)
        if (now != server) { server = now; reload() }   // the address was changed on the setup screen
    }

    override fun onPause() { web.onPause(); super.onPause() }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        web.settings.textZoom = (newConfig.fontScale * 100).toInt()
    }

    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); web.saveState(outState) }

    override fun onDestroy() { if (::bridge.isInitialized) bridge.shutdown(); if (::web.isInitialized) web.destroy(); super.onDestroy() }

    // location permission requested by the bridge
    val locationPermission = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
        bridge.onLocationPermission(r.values.any { it })
    }
}
