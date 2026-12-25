package app.varikal

import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.core.content.IntentCompat
import app.varikal.ui.Main
import app.varikal.ui.Studio
import app.varikal.ui.Place

class MainActivity : ComponentActivity() {
    private val studio: Studio by viewModels()

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        val clear = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT)
        enableEdgeToEdge(clear, clear)
        window.isNavigationBarContrastEnforced = false
        if (saved == null) take(intent)
        setContent {
            // Slow work goes on only while the app is on screen, so the screen stays awake for it.
            val awake = studio.busy || studio.place == Place.SING || studio.place == Place.CONNECT
            LaunchedEffect(awake) { if (awake) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
            Main(studio)
        }
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); take(intent) }

    /** A video or song shared with Varikal from another app. */
    private fun take(i: Intent?) {
        val uri: Uri? = when (i?.action) { Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(i, Intent.EXTRA_STREAM, Uri::class.java); Intent.ACTION_VIEW -> i.data; else -> null }
        if (uri?.scheme == "content") studio.shared = uri
    }

    override fun onStop() { super.onStop(); studio.player.pause(); studio.flush() }
}
