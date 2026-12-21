package site.dragonquant0.session

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

// Keeps the app's process, and so its live connection to the server, running while the
// phone is locked or another app is in front; the ongoing notification is what Android
// asks for in return. The app starts it when opened and stops it after the close.
class SessionService : Service() {
  companion object {
    private const val SESSION_CHANNEL = "session"
    private const val SIGNAL_CHANNEL = "signals"
    private const val SESSION_NOTIFICATION = 1001
    private const val EXTRA_TITLE = "title"
    private const val EXTRA_TEXT = "text"

    // the CPU stays awake for the live connection's ping (each 25 s): asleep, the server takes
    // the phone for gone and the mobile network drops the idle connection. Renewed at each
    // phase change (start, update), so longer than the longest phase (midnight to the open).
    private const val WAKE_LOCK_MS = 10 * 3600 * 1000L

    @Volatile
    var running = false

    private var wakeLock: PowerManager.WakeLock? = null

    // false when Android refuses: a start from the background on Android 12+
    fun start(context: Context, title: String, text: String): Boolean {
      val intent = Intent(context, SessionService::class.java)
        .putExtra(EXTRA_TITLE, title)
        .putExtra(EXTRA_TEXT, text)
      return try {
        ContextCompat.startForegroundService(context, intent)
        true
      } catch (error: Exception) {
        false
      }
    }

    fun stop(context: Context) {
      context.stopService(Intent(context, SessionService::class.java))
    }

    // the running service's text (the phase changed): the same notification posted again,
    // which, unlike starting the service, Android allows from the background
    fun update(context: Context, title: String, text: String): Boolean {
      if (!running) {
        return false
      }
      holdCpu(context)
      return try {
        NotificationManagerCompat.from(context).notify(SESSION_NOTIFICATION, sessionNotification(context, title, text))
        true
      } catch (error: SecurityException) {
        false
      }
    }

    // a ticket while the app is not in front: a system notification that rings
    fun notifySignal(context: Context, id: Int, title: String, text: String): Boolean {
      ensureChannels(context)
      val manager = NotificationManagerCompat.from(context)
      if (!manager.areNotificationsEnabled()) {
        return false
      }
      val notification = NotificationCompat.Builder(context, SIGNAL_CHANNEL)
        .setSmallIcon(context.applicationInfo.icon)
        .setContentTitle(title)
        .setContentText(text)
        .setStyle(NotificationCompat.BigTextStyle().bigText(text))
        .setPriority(NotificationCompat.PRIORITY_HIGH)
        .setCategory(NotificationCompat.CATEGORY_MESSAGE)
        .setAutoCancel(true)
        .setContentIntent(openApp(context))
        .build()
      return try {
        manager.notify(id, notification)
        true
      } catch (error: SecurityException) {
        false
      }
    }

    private fun sessionNotification(context: Context, title: String, text: String) =
      NotificationCompat.Builder(context, SESSION_CHANNEL)
        .setSmallIcon(context.applicationInfo.icon)
        .setContentTitle(title)
        .setContentText(text)
        .setOngoing(true)
        .setOnlyAlertOnce(true)
        .setContentIntent(openApp(context))
        .build()

    @Synchronized
    private fun holdCpu(context: Context) {
      val lock = wakeLock ?: context.getSystemService(PowerManager::class.java)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "followapp:session")
        .apply { setReferenceCounted(false) }
        .also { wakeLock = it }
      lock.acquire(WAKE_LOCK_MS)
    }

    @Synchronized
    private fun releaseCpu() {
      wakeLock?.let { if (it.isHeld) it.release() }
    }

    // the channels' names show in the phone's notification settings: Chinese, the members read them
    private fun ensureChannels(context: Context) {
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
        return
      }
      val manager = context.getSystemService(NotificationManager::class.java)
      manager.createNotificationChannel(
        NotificationChannel(SESSION_CHANNEL, "交易时段接收", NotificationManager.IMPORTANCE_LOW))
      manager.createNotificationChannel(
        NotificationChannel(SIGNAL_CHANNEL, "跟仓信号", NotificationManager.IMPORTANCE_HIGH))
    }

    private fun openApp(context: Context): PendingIntent? {
      val launch = context.packageManager.getLaunchIntentForPackage(context.packageName) ?: return null
      launch.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
      return PendingIntent.getActivity(context, 0, launch,
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
  }

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    ensureChannels(this)
    val notification = sessionNotification(this, intent?.getStringExtra(EXTRA_TITLE) ?: "",
      intent?.getStringExtra(EXTRA_TEXT) ?: "")
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
      startForeground(SESSION_NOTIFICATION, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
    } else {
      startForeground(SESSION_NOTIFICATION, notification)
    }
    holdCpu(this)
    running = true
    // killed by the system: not restarted without the app (the app starts it when opened)
    return START_NOT_STICKY
  }

  override fun onDestroy() {
    running = false
    releaseCpu()
    super.onDestroy()
  }

  override fun onBind(intent: Intent?): IBinder? = null
}
