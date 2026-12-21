package com.agrisense.fieldlab

import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.updatePadding
import com.google.android.material.button.MaterialButton
import com.google.android.material.progressindicator.LinearProgressIndicator
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/** First run (and More > Server address): type the server address, check that AgriSense answers, save it. */
class SetupActivity : AppCompatActivity() {

    private val io = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)

        val root = findViewById<View>(R.id.setupRoot)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            v.updatePadding(left = bars.left, top = bars.top, right = bars.right, bottom = maxOf(bars.bottom, ime.bottom))
            insets
        }

        val layout = findViewById<TextInputLayout>(R.id.serverLayout)
        val field = findViewById<TextInputEditText>(R.id.server)
        val connect = findViewById<MaterialButton>(R.id.connect)
        val checking = findViewById<LinearProgressIndicator>(R.id.checking)
        if (!Prefs.isCloud(this)) field.setText(Prefs.server(this))

        fun tryConnect() {
            val url = Prefs.normalise(field.text?.toString().orEmpty())
            if (url.isEmpty()) { layout.error = getString(R.string.setup_empty); return }
            layout.error = null
            connect.isEnabled = false
            connect.setText(R.string.setup_checking)
            checking.visibility = View.VISIBLE
            io.execute {
                val ok = answers(url)
                runOnUiThread {
                    checking.visibility = View.GONE
                    connect.isEnabled = true
                    connect.setText(R.string.setup_connect)
                    if (ok) {
                        Prefs.setServer(this, url)
                        root.performHapticFeedback(if (android.os.Build.VERSION.SDK_INT >= 30) android.view.HapticFeedbackConstants.CONFIRM else android.view.HapticFeedbackConstants.VIRTUAL_KEY)
                        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP))
                        finish()
                    } else {
                        layout.error = getString(R.string.setup_failed)
                    }
                }
            }
        }
        connect.setOnClickListener { tryConnect() }
        findViewById<MaterialButton>(R.id.useCloud).setOnClickListener { field.setText(Prefs.CLOUD); tryConnect() }
        field.setOnEditorActionListener { _, id, _ -> if (id == EditorInfo.IME_ACTION_GO) { tryConnect(); true } else false }
    }

    /** True when the address serves the AgriSense app manifest. */
    private fun answers(base: String): Boolean = try {
        val c = URL("$base/manifest.webmanifest").openConnection() as HttpURLConnection
        c.connectTimeout = 5000; c.readTimeout = 5000
        val ok = c.responseCode == 200 && c.inputStream.bufferedReader().use { it.readText() }.contains("AgriSense")
        c.disconnect(); ok
    } catch (e: Exception) { false }

    override fun onDestroy() { io.shutdownNow(); super.onDestroy() }
}
