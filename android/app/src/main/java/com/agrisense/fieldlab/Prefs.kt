package com.agrisense.fieldlab

import android.content.Context

/** Where the AgriSense server is: the online server by default, or a laptop address set on
 *  More > Server address. */
object Prefs {
    private const val FILE = "agrisense"
    private const val KEY_SERVER = "server"

    /** The hosted AgriSense (Hugging Face Space). Change it here if your Space has another address. */
    const val CLOUD = "https://likhithgowdam-agrisense.hf.space"

    fun server(context: Context): String =
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(KEY_SERVER, null) ?: CLOUD

    fun isCloud(context: Context): Boolean = server(context) == CLOUD

    fun setServer(context: Context, url: String) {
        context.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString(KEY_SERVER, url).apply()
    }

    /** "192.168.1.5:8000" -> "http://192.168.1.5:8000"; trailing slashes removed. */
    fun normalise(input: String): String {
        var s = input.trim().trimEnd('/')
        if (s.isEmpty()) return s
        if (!s.startsWith("http://", ignoreCase = true) && !s.startsWith("https://", ignoreCase = true)) s = "http://$s"
        return s
    }
}
