package bd.deepnetlab.chaops_oncall

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {

    private var channel: MethodChannel? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val ch = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
        channel = ch
        ch.setMethodCallHandler { call, result -> handleChatHead(call, result) }
        ChatHeadService.listener = { event -> runOnUiThread { ch.invokeMethod(event, null) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra(ChatHeadService.EXTRA_OPEN_INBOX, false)) {
            channel?.invokeMethod("openInbox", null)
        }
    }

    override fun onDestroy() {
        ChatHeadService.listener = null
        channel = null
        super.onDestroy()
    }

    private fun handleChatHead(call: MethodCall, result: MethodChannel.Result) {
        try {
            when (call.method) {
                "canDrawOverlays" -> result.success(canDraw())
                "openOverlaySettings" -> {
                    val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
                    startActivity(intent)
                    result.success(null)
                }
                "show" -> {
                    if (!canDraw()) {
                        result.error("no_overlay_permission", "Display over other apps is not allowed yet", null)
                    } else {
                        ChatHeadService.start(this)
                        result.success(null)
                    }
                }
                "hide" -> {
                    ChatHeadService.stop(this)
                    result.success(null)
                }
                "update" -> {
                    val count = call.argument<Int>("count") ?: 0
                    val title = call.argument<String>("title") ?: ""
                    ChatHeadService.setWaiting(count, title)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        } catch (e: ActivityNotFoundException) {
            result.error("no_settings_screen", "This phone has no screen for Display over other apps", null)
        } catch (e: Exception) {
            // The system can refuse a foreground start (Android 12 and later), or the platform can throw.
            result.error("chat_head_failed", e.javaClass.simpleName + ": " + (e.message ?: ""), null)
        }
    }

    private fun canDraw(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(this)

    companion object {
        private const val CHANNEL = "chaops/chat_head"
    }
}
