package site.dragonquant0.session

import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.ReactContext
import com.facebook.react.bridge.UiThreadUtil
import com.facebook.react.jstasks.HeadlessJsTaskConfig
import com.facebook.react.jstasks.HeadlessJsTaskContext
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

// What the app's JavaScript calls (src/platform/session.ts).
class SessionModule : Module() {
  companion object {
    // registered by src/platform/session.ts; it never ends by itself
    private const val KEEP_ALIVE_TASK = "FollowappSession"
  }

  private val context
    get() = requireNotNull(appContext.reactContext) { "no React context" }

  private var keepAliveTask: Int? = null

  override fun definition() = ModuleDefinition {
    Name("FollowappSession")

    Function("start") { title: String, text: String ->
      val started = SessionService.start(context, title, text)
      if (started) {
        keepTimers()
      }
      started
    }

    Function("update") { title: String, text: String ->
      SessionService.update(context, title, text)
    }

    Function("stop") {
      releaseTimers()
      SessionService.stop(context)
    }

    Function("isRunning") {
      SessionService.running
    }

    Function("notify") { id: Int, title: String, text: String ->
      SessionService.notifySignal(context, id, title, text)
    }

    OnDestroy {
      releaseTimers()
    }
  }

  // React Native pauses the JavaScript timers (the live connection's ping and reconnect)
  // when the app leaves the screen, unless a headless task runs: one runs while the service does
  private fun keepTimers() {
    val react = appContext.reactContext as? ReactContext ?: return
    UiThreadUtil.runOnUiThread {
      val tasks = HeadlessJsTaskContext.getInstance(react)
      val running = keepAliveTask
      if (running == null || !tasks.isTaskRunning(running)) {
        keepAliveTask = tasks.startTask(
          HeadlessJsTaskConfig(KEEP_ALIVE_TASK, Arguments.createMap(), 0, true))
      }
    }
  }

  private fun releaseTimers() {
    val react = appContext.reactContext as? ReactContext ?: return
    UiThreadUtil.runOnUiThread {
      keepAliveTask?.let { HeadlessJsTaskContext.getInstance(react).finishTask(it) }
      keepAliveTask = null
    }
  }
}
