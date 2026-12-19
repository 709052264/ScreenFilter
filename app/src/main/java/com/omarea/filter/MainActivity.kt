package com.omarea.filter

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.provider.Settings
import android.view.KeyEvent
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.widget.*
import androidx.annotation.RequiresApi
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.Toolbar
import com.omarea.common.ui.DialogHelper
import com.omarea.filter.common.RadioGroupSimulator
import com.omarea.filter.common.SystemProperty
import kotlinx.android.synthetic.main.content_main.*
import java.util.*


class MainActivity : AppCompatActivity() {
    private lateinit var config: SharedPreferences
    private var timer: Timer? = null
    private var myHandler = Handler()
    private lateinit var systemBrightnessModeObserver: ContentObserver

    /*
    private val OVERLAY_PERMISSION_REQ_CODE = 0
    private fun askForPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            if (!Settings.canDrawOverlays(this)) {
                val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName()))
                startActivityForResult(intent, OVERLAY_PERMISSION_REQ_CODE);
                return
            }
        }
    }
    */

    private var filterEnabled = GlobalStatus.filterEnabled
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val intent = this.intent
        if (intent != null && intent.action != null) {
            val action = intent.action
            if (action == "open") {
                if (!GlobalStatus.filterEnabled && GlobalStatus.filterOpen != null) {
                    GlobalStatus.filterOpen?.run()
                }
                Toast.makeText(this, "滤镜已开启", Toast.LENGTH_SHORT).show()
                finish()
                return
            } else if (action == "close") {
                if (GlobalStatus.filterEnabled && GlobalStatus.filterClose != null) {
                    GlobalStatus.filterClose?.run()
                }
                Toast.makeText(this, "滤镜已关闭", Toast.LENGTH_SHORT).show()
                finish()
                return
            }
        }

        setTheme(if (filterEnabled) R.style.AppTheme_Default else R.style.AppTheme_OFF)

        if (GlobalStatus.sampleData == null) {
            GlobalStatus.sampleData = SampleData(applicationContext)
        }
        config = getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)

        setContentView(R.layout.activity_main)
        val toolbar = findViewById<Toolbar>(R.id.toolbar)
        setSupportActionBar(toolbar)
        FilterSample().getFilterAlpha(40)

        // 启用滤镜
        filter_switch.setOnClickListener { v ->
            val filterSwitch = v as CompoundButton
            if (filterSwitch.isChecked) {
                if (GlobalStatus.filterOpen == null) {
                    Toast.makeText(this, R.string.accessibility_service_required, Toast.LENGTH_SHORT).show()
                    filterSwitch.isChecked = false
                    try {
                        startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                    } catch (ex: java.lang.Exception) {
                    }
                } else {
                    config.edit().putBoolean(SpfConfig.FILTER_AUTO_START, true).apply()
                    GlobalStatus.filterOpen!!.run()
                    recreate()
                }
            } else {
                if (GlobalStatus.filterClose != null) {
                    GlobalStatus.filterClose!!.run()
                }
                config.edit().putBoolean(SpfConfig.FILTER_AUTO_START, false).apply()
                recreate()
            }
        }

        // 屏幕滤镜强度偏移量
        brightness_offset.max = SpfConfig.BRIGTHNESS_OFFSET_LEVELS
        brightness_offset.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}

            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                val lightLuxOffset = progress - (brightness_offset.max / 2)
                config.edit().putInt(SpfConfig.BRIGTHNESS_OFFSET, lightLuxOffset).apply()
                brightness_offset_text.text = (when {
                    lightLuxOffset > 0 -> "+$lightLuxOffset"
                    lightLuxOffset < 0 -> lightLuxOffset.toString()
                    else -> "100"
                }) + "%"
                filterRefresh()
            }
        })
        brightness_offset.progress = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) + (brightness_offset.max / 2)

        // 亮度微调的光照上限:环境光超过此值时,亮度微调按 0% 计算;最右边 = 不限制
        val offsetLimitSteps = intArrayOf(1, 2, 3, 5, 10, 15, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700, 1000, 1500, 2000, 3000, 5000, 7000, 10000)
        fun offsetLimitText(progress: Int): String {
            return if (progress >= offsetLimitSteps.size) "不限制" else offsetLimitSteps[progress].toString() + "Lux"
        }
        brightness_offset_limit.max = offsetLimitSteps.size
        val savedOffsetLimit = config.getFloat(SpfConfig.BRIGTHNESS_OFFSET_LIMIT, SpfConfig.BRIGTHNESS_OFFSET_LIMIT_DEFAULT)
        val savedOffsetLimitIndex = if (savedOffsetLimit < 0) -1 else offsetLimitSteps.indexOfFirst { it >= savedOffsetLimit }
        brightness_offset_limit.progress = if (savedOffsetLimitIndex < 0) offsetLimitSteps.size else savedOffsetLimitIndex
        brightness_offset_limit_text.text = offsetLimitText(brightness_offset_limit.progress)
        brightness_offset_limit.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                brightness_offset_limit_text.text = offsetLimitText(progress)
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                val progress = seekBar!!.progress
                val limit = if (progress >= offsetLimitSteps.size) -1f else offsetLimitSteps[progress].toFloat()
                config.edit().putFloat(SpfConfig.BRIGTHNESS_OFFSET_LIMIT, limit).apply()
                GlobalStatus.filterRefresh?.run()
            }
        })

        // 横屏优化
        landscape_optimize.isChecked = config.getBoolean(SpfConfig.LANDSCAPE_OPTIMIZE, SpfConfig.LANDSCAPE_OPTIMIZE_DEFAULT)
        landscape_optimize.setOnClickListener {
            config.edit().putBoolean(SpfConfig.LANDSCAPE_OPTIMIZE, (it as Switch).isChecked).apply()
        }

        // 动态优化（虚拟环境）
        dynamic_optimize.isChecked = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
        dynamic_optimize.setOnClickListener {
            config.edit().putBoolean(SpfConfig.DYNAMIC_OPTIMIZE, (it as Switch).isChecked).apply()
            GlobalStatus.filterRefresh?.run()
        }

        val limitLux = config.getFloat(SpfConfig.DYNAMIC_OPTIMIZE_LIMIT, SpfConfig.DYNAMIC_OPTIMIZE_LIMIT_DEFAULT)
        dynamic_optimize_limit.progress = (limitLux * 10).toInt()
        dynamic_optimize_limit_text.text = limitLux.toString() + "Lux"
        dynamic_optimize_limit.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                dynamic_optimize_limit_text.text = (progress / 10f).toString() + "Lux"
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                config.edit().putFloat(SpfConfig.DYNAMIC_OPTIMIZE_LIMIT, seekBar!!.progress / 10f).apply()
                GlobalStatus.filterRefresh?.run()
            }
        })

        // 夜间模式强度(0~200,默认 100 = 和原来一样)
        val nightStrength = NightScheduleConfig.getStrengthPercent(config)
        night_strength.progress = nightStrength / 10
        night_strength_text.text = nightStrength.toString()
        night_strength.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                night_strength_text.text = (progress * 10).toString()
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                NightScheduleConfig.setStrengthPercent(config, (seekBar?.progress ?: 10) * 10)
                GlobalStatus.filterRefresh?.run()
            }
        })

        // 夜间模式时间段:到点自动打开 / 关闭夜间模式
        night_schedule_enabled.isChecked = NightScheduleConfig.isEnabled(config)
        night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(NightScheduleConfig.getStart(config))
        night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(NightScheduleConfig.getEnd(config))
        night_schedule_enabled.setOnClickListener {
            NightScheduleConfig.setEnabled(config, night_schedule_enabled.isChecked)
            applyNightSchedule()
        }
        night_schedule_start.setOnClickListener {
            pickNightTime(NightScheduleConfig.getStart(config)) { minutes ->
                NightScheduleConfig.setStart(config, minutes)
                night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(minutes)
                applyNightSchedule()
            }
        }
        night_schedule_end.setOnClickListener {
            pickNightTime(NightScheduleConfig.getEnd(config)) { minutes ->
                NightScheduleConfig.setEnd(config, minutes)
                night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(minutes)
                applyNightSchedule()
            }
        }

        // 息屏关闭
        lock_off.isChecked = config.getBoolean(SpfConfig.SCREEN_OFF_CLOSE, SpfConfig.SCREEN_OFF_CLOSE_DEFAULT)
        lock_off.setOnClickListener {
            config.edit().putBoolean(SpfConfig.SCREEN_OFF_CLOSE, (it as Switch).isChecked).apply()
        }

        // 自动亮度
        val contentResolver = contentResolver
        auto_adjustment.run {
            setOnCheckedChangeListener { _, isChecked ->
                auto_adjustment_more.visibility = if (isChecked) View.VISIBLE else View.GONE
                night_mode_card.visibility = if (isChecked) View.VISIBLE else View.GONE
            }
            isChecked = Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE) == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC

            setOnClickListener {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Settings.System.canWrite(context)) {
                    val current = Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
                    if (current == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC) {
                        Settings.System.putInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
                    } else {
                        Settings.System.putInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC)
                    }
                } else {
                    it.isEnabled = true
                    Toast.makeText(context, getString(R.string.write_settings_unallowed), Toast.LENGTH_LONG).show()
                    (it as Checkable).isChecked = Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE) == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC
                }
            }

            auto_adjustment_more.visibility = if (isChecked) View.VISIBLE else View.GONE
            night_mode_card.visibility = if (isChecked) View.VISIBLE else View.GONE
        }

        // 亮度控制通知
        brightness_controller.isChecked = config.getBoolean(SpfConfig.BRIGHTNESS_CONTROLLER, SpfConfig.BRIGHTNESS_CONTROLLER_DEFAULT)
        brightness_controller.setOnClickListener {
            val checkable = it as Checkable
            if (checkable.isChecked) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                    if (!Settings.System.canWrite(this)) {
                        Toast.makeText(this, getString(R.string.write_settings_unallowed), Toast.LENGTH_SHORT).show()
                        checkable.isChecked = false
                        requestWriteSettings()
                    }
                } else {
                    android.Manifest.permission.WRITE_SETTINGS
                    Toast.makeText(this, getString(R.string.write_settings_unsupported), Toast.LENGTH_SHORT).show()
                    checkable.isChecked = false
                }
            } else {
                NotificationHelper(this).cancelNotification()
            }
            config.edit().putBoolean(SpfConfig.BRIGHTNESS_CONTROLLER, checkable.isChecked).apply()

            try {
                if (checkable.isChecked && GlobalStatus.filterEnabled) {
                    NotificationHelper(this).updateNotification()
                }
            } catch (ex: java.lang.Exception) {
            }
        }

        val p: PackageManager = packageManager
        val startActivity = ComponentName(applicationContext, MainActivity::class.java)
        hide_start_icon.setOnClickListener { v ->
            try {
                if (hide_start_icon.isChecked) {
                    p.setComponentEnabledSetting(startActivity, PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP)
                } else {
                    p.setComponentEnabledSetting(startActivity, PackageManager.COMPONENT_ENABLED_STATE_ENABLED, PackageManager.DONT_KILL_APP)
                }
            } catch (ex: java.lang.Exception) {
                Toast.makeText(v.context, ex.message, Toast.LENGTH_SHORT).show()
            }
        }

        val activityState = p.getComponentEnabledSetting(startActivity)
        hide_start_icon.isChecked = activityState != PackageManager.COMPONENT_ENABLED_STATE_ENABLED && activityState != PackageManager.COMPONENT_ENABLED_STATE_DEFAULT
    }

    @RequiresApi(Build.VERSION_CODES.M)
    private fun requestWriteSettings() {
        val intent = Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS)
        intent.data = Uri.parse("package:$packageName")
        startActivity(intent)
    }

    // 弹出 24 小时制的时间选择,选好后回调"从 0 点开始的分钟数"
    private fun pickNightTime(current: Int, onPicked: (Int) -> Unit) {
        android.app.TimePickerDialog(this, android.app.TimePickerDialog.OnTimeSetListener { _, hour, minute ->
            onPicked(hour * 60 + minute)
        }, current / 60, current % 60, true).show()
    }

    // 立即按时间段判断一次;如果夜间模式的开关因此变化,同步界面并刷新滤镜
    private fun applyNightSchedule() {
        if (NightScheduleConfig.checkSchedule(config)) {
            dynamic_optimize.isChecked = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
            GlobalStatus.filterRefresh?.run()
        }
    }

    // 夜间模式强度现在有没有效果,以及原因:夜间模式的压暗幅度只在特定条件下才不为 0
    private fun getNightStrengthStatus(): String {
        if (!config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)) {
            return "现在:夜间模式开关是关闭的,强度暂时不起作用"
        }
        val lux = if (GlobalStatus.avgLux > -1) GlobalStatus.avgLux else GlobalStatus.currentLux
        val limit = config.getFloat(SpfConfig.DYNAMIC_OPTIMIZE_LIMIT, SpfConfig.DYNAMIC_OPTIMIZE_LIMIT_DEFAULT)
        if (lux > -1 && lux > limit) {
            return "现在:光照 " + String.format("%.1f", lux) + " lux 高于夜间模式的光照上限 " + String.format("%.1f", limit) + " lux,暂不生效"
        }
        val strength = NightScheduleConfig.getStrength(config)
        val schedule = NightScheduleConfig.isEnabled(config)
        val curve = DynamicOptimize().getNightCurveStrength(config)
        if (!schedule && curve <= 0.0) {
            return "现在:当前时间不在夜间曲线内(约 20:50 到次日 7:30),强度暂时不起作用"
        }
        // 纯滤镜模式:直接显示夜间模式让滤镜浓度从多少变成多少,和上面的"滤镜浓度"是同一个数
        if (lux > -1) {
            val density = DynamicOptimize().nightDensity(lux, config)
            if (density != null) {
                val prefix = if (schedule) "现在:按时间段固定压暗," else "现在:夜间曲线压暗,"
                return prefix + "滤镜浓度 " + String.format("%.1f", density.first) + "% → " + String.format("%.1f", density.second) + "%(强度 " + Math.round(strength * 100) + "%)"
            }
        }
        if (schedule) {
            // 开启了时间段:整个时间段内固定力度,不再按内置的时间曲线变化
            return "现在:按时间段固定压暗约 " + Math.round(NightScheduleConfig.FIXED_OFFSET * 100) + "%,按强度调整后约 " + Math.round(DynamicOptimize.effectiveDim(NightScheduleConfig.FIXED_OFFSET, strength) * 100) + "%"
        }
        return "现在:夜间曲线压暗约 " + Math.round(curve * 100) + "%,按强度调整后约 " + Math.round(DynamicOptimize.effectiveDim(curve, strength) * 100) + "%"
    }

    private fun restartFilter() {
        if (GlobalStatus.filterEnabled) {
            GlobalStatus.filterClose?.run()
            GlobalStatus.filterOpen?.run()
        }
    }

    private fun filterRefresh() {
        if (GlobalStatus.filterEnabled && GlobalStatus.filterRefresh != null) {
            GlobalStatus.filterRefresh!!.run()
        }
    }

    @SuppressLint("SetTextI18n")
    private fun updateInfo() {
        myHandler.post {
            if (GlobalStatus.currentLux > -1) {
                light_lux.text = String.format("%.2flux", GlobalStatus.currentLux)
            } else {
                light_lux.text = ""
            }
            if (GlobalStatus.avgLux > -1) {
                light_lux_avg.text = String.format("%.2flux", GlobalStatus.avgLux)
            } else {
                light_lux_avg.text = ""
            }
            if (GlobalStatus.filterEnabled) {
                filter_light.text = (GlobalStatus.currentFilterBrightness / 10f).toString() + "%"
            } else {
                filter_light.text = "×"
            }
            filter_alpha.text = ((GlobalStatus.currentFilterAlpah * 1000 / FilterViewConfig.FILTER_MAX_ALPHA).toInt() / 10.0).toString() + "%"

            brightness_offset.progress = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) + (brightness_offset.max / 2)

            // 夜间模式的开关可能被"夜间模式时间段"自动切换:先判断一次,再把界面同步成设置里的状态
            if (NightScheduleConfig.checkSchedule(config)) {
                GlobalStatus.filterRefresh?.run()
            }
            dynamic_optimize.isChecked = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
            night_strength_status.text = getNightStrengthStatus()
        }
    }

    override fun onResume() {
        super.onResume()

        if (GlobalStatus.filterEnabled && !filterEnabled) {
            filterEnabled = true
            recreate()
            return
        }

        filter_switch.isChecked = GlobalStatus.filterEnabled

        stopTimer()
        timer = Timer()
        timer!!.schedule(object : TimerTask() {
            override fun run() {
                updateInfo()
            }
        }, 0, 1000)

        systemBrightnessModeObserver = object : ContentObserver(Handler()) {
            override fun onChange(selfChange: Boolean, uri: Uri?) {
                super.onChange(selfChange, uri)
                auto_adjustment.isChecked = Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE) == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC
            }
        }
        contentResolver.registerContentObserver(Settings.System.getUriFor(Settings.System.SCREEN_BRIGHTNESS_MODE), true, systemBrightnessModeObserver)

        if (!(config.contains(SpfConfig.SCREENT_MAX_LIGHT) && config.contains(SpfConfig.TARGET_DEVICE))) {
            Handler().postDelayed({
                openGuide()
            }, 30)
        }
    }

    override fun onPause() {
        stopTimer()
        contentResolver.unregisterContentObserver(systemBrightnessModeObserver)
        super.onPause()
    }

    private fun stopTimer() {
        if (this.timer != null) {
            timer!!.cancel()
            timer = null
        }
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.menu_main, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        val id = item.itemId
        return if (id == R.id.sample_edit) {
            if (!GlobalStatus.filterEnabled) {
                Toast.makeText(this, R.string.please_enable_filter, Toast.LENGTH_LONG).show()
                return true
            }

            try {
                val intent = Intent(this, SampleEditActivity::class.java)
                startActivityForResult(intent, if (GlobalStatus.filterEnabled) 1 else 0)
            } catch (ex: Exception) {
            }
            return true
        } else if (id == R.id.question) {
            try {
                val intent = Intent(this, HelpActivity::class.java)
                startActivity(intent)
            } catch (ex: Exception) {
            }
            return true
        } else super.onOptionsItemSelected(item)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            setExcludeFromRecents()
        }
        return super.onKeyDown(keyCode, event)
    }

    private fun setExcludeFromRecents(exclude: Boolean? = null) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            try {
                val service = this.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
                for (task in service.appTasks) {
                    if (task.taskInfo.id == this.taskId) {
                        task.setExcludeFromRecents(true)
                    }
                }
            } catch (ex: Exception) {
            }
        } else {
            Toast.makeText(this, "您的系统版本过低，暂不支持隐藏后台功能~", Toast.LENGTH_SHORT).show()
        }
    }

    private fun openGuide() {
        val dialog = layoutInflater.inflate(R.layout.dialog_guide, null)
        val guideAmoled = dialog.findViewById<CompoundButton>(R.id.guide_amoled)
        val guideLcd = dialog.findViewById<CompoundButton>(R.id.guide_lcd)
        RadioGroupSimulator(guideAmoled, guideLcd)

        if (SystemProperty().isOLED()) {
            guideAmoled.isChecked = true
        }

        var dialogWrap: DialogHelper.DialogWrap? = null
        dialog.findViewById<View>(R.id.guide_next).setOnClickListener {
            if (guideAmoled.isChecked || guideLcd.isChecked) {
                try {
                    val contentResolver = contentResolver
                    val current = Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS)
                    if (current >= 100) {
                        config.edit().putInt(SpfConfig.SCREENT_MAX_LIGHT, current).apply()
                        if (guideLcd.isChecked) {
                            config.edit().putInt(SpfConfig.TARGET_DEVICE, SpfConfig.TARGET_DEVICE_LCD).apply()
                        } else {
                            config.edit().putInt(SpfConfig.TARGET_DEVICE, SpfConfig.TARGET_DEVICE_AMOLED).apply()
                        }
                        GlobalStatus.sampleData!!.readConfig(true)
                        myHandler.postDelayed({
                            dialogWrap?.dismiss()
                            recreate()
                        }, 200)
                    } else {
                        Toast.makeText(this, getString(R.string.step_warn), Toast.LENGTH_SHORT).show()
                    }
                } catch (ex: Exception) {
                    Toast.makeText(this, getString(R.string.guide_fail), Toast.LENGTH_SHORT).show()
                }
            }
        }
        dialogWrap = DialogHelper.customDialog(this, dialog).setCancelable(false)
    }
}
