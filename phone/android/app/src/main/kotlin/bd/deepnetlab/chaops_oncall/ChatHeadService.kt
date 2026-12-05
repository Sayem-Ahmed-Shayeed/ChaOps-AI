package bd.deepnetlab.chaops_oncall

import android.animation.ValueAnimator
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView

/**
 * Sardar's floating chat head: a round bubble over every other app, with the count of messages that wait
 * for a person. It can be dragged to a side edge (it snaps there), tapped to open the inbox, and removed by
 * dragging it onto the close target at the bottom or by a long press.
 *
 * It runs as a foreground service (specialUse) with a low-importance ongoing notification. It is started
 * only from the app's own screen, when the user turns the chat head on, and never starts itself.
 */
class ChatHeadService : Service() {

    private lateinit var windowManager: WindowManager
    private var bubble: View? = null
    private var badge: TextView? = null
    private var closeTarget: TextView? = null
    private var params: WindowManager.LayoutParams? = null
    private var snapAnimator: ValueAnimator? = null
    private val handler = Handler(Looper.getMainLooper())
    private var longPress: Runnable? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        createChannel()
        // Must run within a few seconds of the start request, before anything else.
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        running = true
        instance = this
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!Settings.canDrawOverlays(this)) {
            // The user took the permission back: nothing to draw.
            stopSelf()
            return START_NOT_STICKY
        }
        if (bubble == null) addBubble()
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        running = false
        instance = null
        longPress?.let { handler.removeCallbacks(it) }
        snapAnimator?.cancel()
        removeCloseTarget()
        bubble?.let { safeRemove(it) }
        bubble = null
        badge = null
        params = null
        super.onDestroy()
    }

    private fun addBubble() {
        val size = dp(BUBBLE_DP)
        val mark = TextView(this).apply {
            text = "S"
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor(LEAF))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
            background = circle(PINE)
            elevation = dp(6).toFloat()
        }
        val red = TextView(this).apply {
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
            background = circle(RED)
            setPadding(dp(4), 0, dp(4), 0)
            visibility = View.GONE
        }
        val root = FrameLayout(this).apply {
            addView(mark, FrameLayout.LayoutParams(size, size))
            addView(
                red,
                FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, dp(18)).apply {
                    gravity = Gravity.TOP or Gravity.END
                },
            )
            contentDescription = "Sardar"
        }
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayType(),
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = screenWidth() - size
            y = dp(160)
            title = "Sardar chat head"
        }
        root.setOnTouchListener(BubbleTouch(lp))
        try {
            windowManager.addView(root, lp)
        } catch (e: RuntimeException) {
            // No permission or no window token: give up quietly, the app shows the error on its own screen.
            stopSelf()
            return
        }
        bubble = root
        badge = red
        params = lp
        applyBadge()
    }

    /** Drag to move, snap to the nearest side on release, tap to open, drop on the close target or long press to close. */
    private inner class BubbleTouch(private val lp: WindowManager.LayoutParams) : View.OnTouchListener {
        private var startX = 0
        private var startY = 0
        private var touchX = 0f
        private var touchY = 0f
        private var dragging = false
        private val slop = ViewConfiguration.get(this@ChatHeadService).scaledTouchSlop

        override fun onTouch(v: View, e: MotionEvent): Boolean {
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    snapAnimator?.cancel()
                    startX = lp.x
                    startY = lp.y
                    touchX = e.rawX
                    touchY = e.rawY
                    dragging = false
                    pressDone = false
                    longPress = Runnable {
                        if (!dragging && !pressDone) {
                            pressDone = true
                            closeHead()
                        }
                    }
                    handler.postDelayed(longPress!!, ViewConfiguration.getLongPressTimeout().toLong())
                    return true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - touchX
                    val dy = e.rawY - touchY
                    if (!dragging && (Math.abs(dx) > slop || Math.abs(dy) > slop)) {
                        dragging = true
                        longPress?.let { handler.removeCallbacks(it) }
                        showCloseTarget()
                    }
                    if (dragging) {
                        lp.x = startX + dx.toInt()
                        lp.y = (startY + dy.toInt()).coerceIn(0, maxY())
                        safeUpdate(v)
                        closeTarget?.isPressed = overCloseTarget()
                    }
                    return true
                }
                MotionEvent.ACTION_UP -> {
                    longPress?.let { handler.removeCallbacks(it) }
                    if (dragging) {
                        val onTarget = overCloseTarget()
                        removeCloseTarget()
                        if (onTarget) closeHead() else snapToSide()
                    } else if (!pressDone) {
                        pressDone = true
                        openApp()
                    }
                    return true
                }
                MotionEvent.ACTION_CANCEL -> {
                    longPress?.let { handler.removeCallbacks(it) }
                    if (dragging) {
                        removeCloseTarget()
                        snapToSide()
                    }
                    return true
                }
            }
            return false
        }

        private var pressDone = false
    }

    private fun closeHead() {
        longPress?.let { handler.removeCallbacks(it) }
        listener?.invoke(EVENT_CLOSED)
        stopSelf()
    }

    private fun openApp() {
        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            putExtra(EXTRA_OPEN_INBOX, true)
        }
        try {
            startActivity(intent)
        } catch (e: RuntimeException) {
            // The activity could not start (for example the system refused it): nothing else to do.
        }
    }

    private fun snapToSide() {
        val lp = params ?: return
        val size = dp(BUBBLE_DP)
        val target = if (lp.x + size / 2 < screenWidth() / 2) 0 else screenWidth() - size
        snapAnimator?.cancel()
        snapAnimator = ValueAnimator.ofInt(lp.x, target).apply {
            duration = 160
            addUpdateListener {
                lp.x = it.animatedValue as Int
                bubble?.let { v -> safeUpdate(v) }
            }
            start()
        }
    }

    private fun showCloseTarget() {
        if (closeTarget != null) return
        val size = dp(CLOSE_DP)
        val target = TextView(this).apply {
            text = "×"
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 28f)
            background = circle(RED)
            contentDescription = "Close the Sardar chat head"
        }
        val lp = WindowManager.LayoutParams(
            size,
            size,
            overlayType(),
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (screenWidth() - size) / 2
            y = closeTop()
        }
        try {
            windowManager.addView(target, lp)
            closeTarget = target
        } catch (e: RuntimeException) {
            closeTarget = null
        }
    }

    private fun removeCloseTarget() {
        closeTarget?.let { safeRemove(it) }
        closeTarget = null
    }

    /** Whether the bubble's centre is over the close target. */
    private fun overCloseTarget(): Boolean {
        val lp = params ?: return false
        val size = dp(BUBBLE_DP)
        val cx = lp.x + size / 2
        val cy = lp.y + size / 2
        val tx = screenWidth() / 2
        val ty = closeTop() + dp(CLOSE_DP) / 2
        val radius = dp(CLOSE_DP)
        val dx = (cx - tx).toLong()
        val dy = (cy - ty).toLong()
        return dx * dx + dy * dy <= radius.toLong() * radius.toLong()
    }

    private fun closeTop(): Int = screenHeight() - dp(CLOSE_BOTTOM_DP) - dp(CLOSE_DP)

    private fun maxY(): Int = screenHeight() - dp(BUBBLE_DP)

    private fun applyBadge() {
        val b = badge ?: return
        if (waitingCount > 0) {
            b.text = if (waitingCount > 99) "99+" else waitingCount.toString()
            b.visibility = View.VISIBLE
        } else {
            b.visibility = View.GONE
        }
        bubble?.contentDescription = if (waitingCount > 0) {
            "Sardar: $waitingCount ${if (waitingCount == 1) "message" else "messages"} waiting" +
                (if (waitingTitle.isNotBlank()) ". Latest: $waitingTitle" else "")
        } else {
            "Sardar: no messages waiting"
        }
    }

    private fun safeUpdate(v: View) {
        val lp = params ?: return
        try {
            windowManager.updateViewLayout(v, lp)
        } catch (e: RuntimeException) {
            // The view is already gone (the service is stopping): ignore.
        }
    }

    private fun safeRemove(v: View) {
        try {
            windowManager.removeView(v)
        } catch (e: RuntimeException) {
            // Already removed.
        }
    }

    private fun screenWidth(): Int = metrics().first

    private fun screenHeight(): Int = metrics().second

    @Suppress("DEPRECATION")
    private fun metrics(): Pair<Int, Int> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = windowManager.currentWindowMetrics.bounds
            Pair(b.width(), b.height())
        } else {
            val dm = android.util.DisplayMetrics()
            windowManager.defaultDisplay.getRealMetrics(dm)
            Pair(dm.widthPixels, dm.heightPixels)
        }

    private fun overlayType(): Int =
        // TYPE_APPLICATION_OVERLAY exists from API 26; minSdk is 24, so the older type is used there.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

    private fun dp(value: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value.toFloat(), resources.displayMetrics).toInt()

    private fun circle(hex: String) = GradientDrawable().apply {
        shape = GradientDrawable.OVAL
        setColor(Color.parseColor(hex))
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(CHANNEL_ID, "Sardar chat head", NotificationManager.IMPORTANCE_LOW)
            channel.setShowBadge(false)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    @Suppress("DEPRECATION")
    private fun buildNotification(): Notification {
        val open = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            putExtra(EXTRA_OPEN_INBOX, true)
        }
        val pending = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            Notification.Builder(this).setPriority(Notification.PRIORITY_LOW)
        }
        return builder
            .setContentTitle("Sardar chat head is on")
            .setContentText("Tap the bubble to open the inbox. Drag it to the bottom to remove it.")
            .setSmallIcon(R.mipmap.ic_launcher)
            .setOngoing(true)
            .setContentIntent(pending)
            .build()
    }

    companion object {
        const val EXTRA_OPEN_INBOX = "chaops.open_inbox"
        const val EVENT_CLOSED = "bubbleClosed"

        private const val CHANNEL_ID = "chat_head"
        private const val NOTIFICATION_ID = 7412
        private const val BUBBLE_DP = 56
        private const val CLOSE_DP = 64
        private const val CLOSE_BOTTOM_DP = 48
        private const val PINE = "#0F3529"
        private const val LEAF = "#C6F36D"
        private const val RED = "#D93025"

        /** Set while the service runs. */
        @Volatile
        var running = false
            private set

        /** Tells Flutter about a close from the bubble itself (the Dart side turns the switch off). */
        @Volatile
        var listener: ((String) -> Unit)? = null

        private var waitingCount = 0
        private var waitingTitle = ""

        /** Starts the service in the foreground. Throws if the system refuses, so the caller can report it. */
        fun start(context: Context) {
            val intent = Intent(context, ChatHeadService::class.java)
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, ChatHeadService::class.java))
        }

        /** Sets the badge and the label. Kept even while the bubble is off, so it is right when it starts. */
        fun setWaiting(count: Int, title: String) {
            waitingCount = count.coerceAtLeast(0)
            waitingTitle = title
            Handler(Looper.getMainLooper()).post { instance?.applyBadge() }
        }

        /** The live service, if it runs. Set by the service itself. */
        @Volatile
        var instance: ChatHeadService? = null
            private set
    }
}
