package com.omarea.filter

import android.content.Context
import android.content.SharedPreferences
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.CompoundButton
import android.widget.SeekBar
import android.widget.SeekBar.OnSeekBarChangeListener
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.omarea.common.model.SelectItem
import com.omarea.common.ui.DialogHelper
import com.omarea.common.ui.DialogItemChooserMini
import com.omarea.filter.common.UITools
import com.omarea.filter.light.LightSensorManager
import kotlinx.android.synthetic.main.activity_sample_edit.*
import kotlinx.android.synthetic.main.content_main.*

class SampleEditActivity : AppCompatActivity() {
    private var filterPopup: View? = null
    private var hasChange = false
    private var alertDialog: DialogHelper.DialogWrap? = null
    private lateinit var config: SharedPreferences
    private lateinit var dynamicOptimize: DynamicOptimize

    /**
     * 获取导航栏高度
     * @param context
     * @return
     */
    fun getNavBarHeight(): Int {
        val resourceId: Int
        val rid = resources.getIdentifier("config_showNavigationBar", "bool", "android")
        if (rid != 0) {
            resourceId = resources.getIdentifier("navigation_bar_height", "dimen", "android")
            return resources.getDimensionPixelSize(resourceId)
        } else {
            return 0
        }
    }

    /**
     * 获取状态栏高度
     */
    fun getStatusHeight(): Int {
        var result = 0
        val resourceId = resources.getIdentifier("status_bar_height", "dimen", "android")
        if (resourceId > 0) {
            result = resources.getDimensionPixelSize(resourceId)
        }
        return result
    }

    private fun filterClose() {
        GlobalStatus.filterManualBrightness = -1
        GlobalStatus.filterManualUpdate?.run()
    }

    private fun filterUpdate(screenBrightness: Int) {
        // 手动预览这个亮度:不要用夜间模式 / 亮度微调算出的精确浓度,按样本曲线显示
        GlobalStatus.alphaOverride = null
        GlobalStatus.filterManualBrightness = screenBrightness
        GlobalStatus.filterManualUpdate?.run()
    }

    private fun filterUpdateByLux(lux: Float): Int? {
        DynamicOptimize().optimizedBrightness(lux, config)?.run {
            GlobalStatus.filterManualBrightness = this
            GlobalStatus.filterManualUpdate?.run()
            return this
        }
        return null
    }

    /**
     * 更新图表
     */
    private fun updateChart() {
        screen_light_min.progress = GlobalStatus.sampleData!!.getScreenMinLight()
        screen_light_min_ratio.setText((screen_light_min.progress / 10.0).toString())
        filter_align_start.isChecked = config.getBoolean(SpfConfig.FILTER_ALIGN_START, SpfConfig.FILTER_ALIGN_START_DEFAULT)
        filter_texture.isChecked = config.getInt(SpfConfig.TEXTURE, SpfConfig.TEXTURE_DEFAULT) != 0

        sample_chart.invalidate()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_sample_edit)
        config = getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)
        dynamicOptimize = DynamicOptimize()

        // 全屏
        window.setFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN, WindowManager.LayoutParams.FLAG_FULLSCREEN)

        // 页面里有输入框:进入页面时不自动弹出键盘,弹出键盘时页面整体上移,避免挡住输入框
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN or WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN)
        findViewById<View>(android.R.id.content).run {
            isFocusableInTouchMode = true
            requestFocus()
        }

        smaple_add.setOnClickListener {
            openSampleCreate()
        }
        smaple_clear.setOnClickListener {
            DialogHelper.confirm(this, getString(R.string.smaple_clear), "", {
                GlobalStatus.sampleData!!.readConfig(true)
                this.hasChange = true
                updateChart()
            })
        }

        // 曲线分段
        btn_curve_segments.setOnClickListener { openCurveSegments() }

        // 导入 / 导出样本数据
        btn_sample_export.setOnClickListener { startSampleExport() }
        btn_sample_import.setOnClickListener { startSampleImport() }

        // 备份 / 恢复所有设置
        btn_backup_all.setOnClickListener { startBackupExport() }
        btn_restore_all.setOnClickListener { startBackupImport() }

        // 平均环境光时长(秒):滑块 0..28 对应 2..30 秒
        val avgLightSeconds = AvgLightConfig.getSeconds(config)
        avg_light_seconds.progress = avgLightSeconds - AvgLightConfig.MIN_SECONDS
        avg_light_seconds_value.text = "$avgLightSeconds 秒"
        avg_light_seconds.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                avg_light_seconds_value.text = "${progress + AvgLightConfig.MIN_SECONDS} 秒"
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                if (seekBar != null) {
                    AvgLightConfig.setSeconds(config, seekBar.progress + AvgLightConfig.MIN_SECONDS)
                }
            }
        })

        // 屏幕最低亮度调整
        screen_light_min.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                var value = progress
                if (progress < 1) {
                    value = 1
                }
                if (GlobalStatus.sampleData!!.getScreenMinLight() != value) {
                    GlobalStatus.sampleData!!.setScreenMinLight(value)
                    hasChange = true
                }
                screen_light_min_ratio.setText((value / 10.0).toString())
            }
        })

        screen_light_minus.setOnClickListener {
            if (screen_light_min.progress > 1) {
                screen_light_min.progress -= 1
            }
        }

        screen_light_plus.setOnClickListener {
            if (screen_light_min.progress < screen_light_min.max - 1) {
                screen_light_min.progress += 1
            } else if (screen_light_min.progress < screen_light_min.max) {
                screen_light_min.progress = screen_light_min.max
            }
        }

        // 最低硬件亮度:右侧的百分比可以直接输入,点键盘的"完成"或点滑块 / 加减按钮后生效
        val screenLightInputMethod = getSystemService(Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
        val screenLightContent = findViewById<View>(android.R.id.content)
        screen_light_min_ratio.setOnFocusChangeListener { _, hasFocus ->
            if (!hasFocus) {
                commitScreenLightInput()
            }
        }
        screen_light_min_ratio.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == android.view.inputmethod.EditorInfo.IME_ACTION_DONE) {
                commitScreenLightInput()
                // 让输入框失去焦点并收起键盘
                screenLightContent.requestFocus()
                screenLightInputMethod.hideSoftInputFromWindow(screenLightContent.windowToken, 0)
                true
            } else {
                false
            }
        }
        val screenLightLeaveInput = View.OnTouchListener { _, event ->
            if (event.action == android.view.MotionEvent.ACTION_DOWN) {
                screenLightContent.requestFocus()
                screenLightInputMethod.hideSoftInputFromWindow(screenLightContent.windowToken, 0)
            }
            false
        }
        screen_light_min.setOnTouchListener(screenLightLeaveInput)
        screen_light_minus.setOnTouchListener(screenLightLeaveInput)
        screen_light_plus.setOnTouchListener(screenLightLeaveInput)

        filter_align_start.setOnClickListener {
            val checked = (it as CompoundButton).isChecked
            config.edit().putBoolean(SpfConfig.FILTER_ALIGN_START, checked).apply()

            restartFilter()
        }

        filter_texture.setOnClickListener {
            val checked = (it as CompoundButton).isChecked
            if (checked) {
                DialogItemChooserMini.singleChooser(this, resources.getStringArray(R.array.filter_texture_items), 0).setCallback(object : DialogItemChooserMini.Callback {
                    override fun onConfirm(selected: List<SelectItem>, status: BooleanArray) {
                        if (status.contains(true)) {
                            config.edit().putInt(SpfConfig.TEXTURE, status.indexOf(true) + 1).apply()
                            GlobalStatus.filterUpdateTexture?.run()
                        } else {
                            it.isChecked = false
                        }
                    }

                    override fun onCancel() {
                        it.isChecked = false
                    }
                }).setTitle(getString(R.string.texture_chooser)).show()
            } else {
                config.edit().putInt(SpfConfig.TEXTURE, 0).apply()
                GlobalStatus.filterUpdateTexture?.run()
            }

        }

        /*
        getContentResolver().registerContentObserver(Settings.System.getUriFor(Settings.System.SCREEN_BRIGHTNESS), true, object:ContentObserver(Handler()) {
            override fun onChange(selfChange: Boolean, uri: Uri?) {
                super.onChange(selfChange, uri)
            }
        })
        getContentResolver().registerContentObserver(Settings.System.getUriFor(Settings.System.SCREEN_BRIGHTNESS_MODE), true, object:ContentObserver(Handler()) {
            override fun onChange(selfChange: Boolean, uri: Uri?) {
                super.onChange(selfChange, uri)
            }
        })
        */
        updateChart()

        setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())
        filter_color.setOnClickListener { openColorPicker() }
    }

    // ---------------- 样本数据导入 / 导出(JSON 文件,走系统文件选择器,不需要存储权限) ----------------
    private val requestSampleExport = 7101
    private val requestSampleImport = 7102

    private fun startSampleExport() {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "application/json"
        intent.putExtra(Intent.EXTRA_TITLE, "screenfilter_samples_$stamp.json")
        startActivityForResult(intent, requestSampleExport)
    }

    private fun startSampleImport() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        // 部分文件管理器不会把 .json 标成 application/json,所以放宽类型
        intent.type = "*/*"
        intent.putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        startActivityForResult(intent, requestSampleImport)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val uri = data?.data
        if (resultCode != android.app.Activity.RESULT_OK || uri == null) {
            return
        }
        when (requestCode) {
            requestSampleExport -> exportSamplesTo(uri)
            requestSampleImport -> importSamplesFrom(uri)
            requestBackupExport -> exportBackupTo(uri)
            requestBackupImport -> importBackupFrom(uri)
        }
    }

    private fun exportSamplesTo(uri: Uri) {
        try {
            val text = GlobalStatus.sampleData!!.exportJson()
            val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("无法写入所选文件")
            output.use { it.write(text.toByteArray(Charsets.UTF_8)) }
            Toast.makeText(this, "样本数据已导出", Toast.LENGTH_SHORT).show()
        } catch (ex: Exception) {
            Toast.makeText(this, "导出失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

    private fun importSamplesFrom(uri: Uri) {
        val text: String = try {
            val input = contentResolver.openInputStream(uri)
                    ?: throw IllegalStateException("无法读取所选文件")
            input.use { it.readBytes().toString(Charsets.UTF_8) }.trimStart('\uFEFF')
        } catch (ex: Exception) {
            Toast.makeText(this, "导入失败:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }
        val count: Int = try {
            GlobalStatus.sampleData!!.checkImportJson(text)
        } catch (ex: Exception) {
            Toast.makeText(this, "文件格式不正确:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }

        DialogHelper.confirm(this, getString(R.string.sample_import), "文件中有 $count 个样本点。导入会替换当前的全部样本数据(包括自定义),建议先导出备份。是否继续?", {
            try {
                GlobalStatus.sampleData!!.importJson(text)
                GlobalStatus.sampleData!!.saveConfig(applicationContext)
                hasChange = false
                updateChart()
                setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())
                Toast.makeText(this@SampleEditActivity, "已导入 $count 个样本点", Toast.LENGTH_SHORT).show()
            } catch (ex: Exception) {
                Toast.makeText(this@SampleEditActivity, "导入失败:" + ex.message, Toast.LENGTH_LONG).show()
            }
        })
    }

    // ---------------- 备份 / 恢复所有设置(全部配置项 + 样本数据,一个 JSON 文件) ----------------
    private val requestBackupExport = 7103
    private val requestBackupImport = 7104

    private fun startBackupExport() {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "application/json"
        intent.putExtra(Intent.EXTRA_TITLE, "screenfilter_backup_$stamp.json")
        startActivityForResult(intent, requestBackupExport)
    }

    private fun startBackupImport() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "*/*"
        intent.putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        startActivityForResult(intent, requestBackupImport)
    }

    private fun readUriText(uri: Uri): String {
        val input = contentResolver.openInputStream(uri)
                ?: throw IllegalStateException("无法读取所选文件")
        return input.use { it.readBytes().toString(Charsets.UTF_8) }.trimStart('\uFEFF')
    }

    private fun exportBackupTo(uri: Uri) {
        try {
            val text = SettingsBackup.export(config, GlobalStatus.sampleData!!)
            val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("无法写入所选文件")
            output.use { it.write(text.toByteArray(Charsets.UTF_8)) }
            Toast.makeText(this, "所有设置已备份", Toast.LENGTH_SHORT).show()
        } catch (ex: Exception) {
            Toast.makeText(this, "备份失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

    private fun importBackupFrom(uri: Uri) {
        val text: String = try {
            readUriText(uri)
        } catch (ex: Exception) {
            Toast.makeText(this, "恢复失败:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }
        val counts: Pair<Int, Int> = try {
            SettingsBackup.check(text, GlobalStatus.sampleData!!)
        } catch (ex: Exception) {
            Toast.makeText(this, "文件格式不正确:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }

        DialogHelper.confirm(this, getString(R.string.restore_all_settings), "文件中有 ${counts.first} 项设置和 ${counts.second} 个样本点。恢复会替换当前的全部设置和样本数据(包括自定义),建议先备份。是否继续?", {
            restoreBackup(text)
        })
    }

    private fun restoreBackup(text: String) {
        try {
            val oldAlignStart = config.getBoolean(SpfConfig.FILTER_ALIGN_START, SpfConfig.FILTER_ALIGN_START_DEFAULT)
            val oldTexture = config.getInt(SpfConfig.TEXTURE, SpfConfig.TEXTURE_DEFAULT)

            SettingsBackup.restore(text, config, GlobalStatus.sampleData!!, applicationContext)

            hasChange = false
            updateChart()
            setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())

            // 和手动切换这两个开关时做的事保持一致
            if (config.getInt(SpfConfig.TEXTURE, SpfConfig.TEXTURE_DEFAULT) != oldTexture) {
                GlobalStatus.filterUpdateTexture?.run()
            }
            if (config.getBoolean(SpfConfig.FILTER_ALIGN_START, SpfConfig.FILTER_ALIGN_START_DEFAULT) != oldAlignStart) {
                restartFilter()
            }

            // 主界面等页面的开关状态是打开时读取的,关闭应用后重新打开才会显示最新设置
            androidx.appcompat.app.AlertDialog.Builder(this)
                    .setTitle(R.string.restore_all_settings)
                    .setMessage("恢复完成。为了让所有页面显示最新的设置,应用将关闭,请重新打开。")
                    .setCancelable(false)
                    .setPositiveButton(android.R.string.ok) { _, _ -> finishAffinity() }
                    .show()
        } catch (ex: Exception) {
            Toast.makeText(this, "恢复失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

    // 最低硬件亮度:把输入框里的百分比(0.1 ~ 100)应用到滑块,输入无效时恢复显示
    private fun commitScreenLightInput() {
        val percent = screen_light_min_ratio.text.toString().trim().replace(',', '.').toDoubleOrNull()
        if (percent != null) {
            var value = Math.round(percent * 10).toInt()
            if (value < 1) {
                value = 1
            }
            if (value > screen_light_min.max) {
                value = screen_light_min.max
            }
            if (value != screen_light_min.progress) {
                screen_light_min.progress = value
            }
        }
        screen_light_min_ratio.setText((screen_light_min.progress / 10.0).toString())
    }

    /**
     * 曲线分段:编辑拐点(光照, 亮度),两个拐点之间按斜率均匀生成样本点
     */
    private fun openCurveSegments() {
        val dialogView = layoutInflater.inflate(R.layout.curve_segment_edit, null)
        val rowsView = dialogView.findViewById<android.widget.LinearLayout>(R.id.segment_rows)
        val fillLogView = dialogView.findViewById<android.widget.CheckBox>(R.id.segment_fill_log)
        val axisLogView = dialogView.findViewById<android.widget.CheckBox>(R.id.segment_axis_log)
        val countView = dialogView.findViewById<android.widget.EditText>(R.id.segment_count)
        var segmentDialog: DialogHelper.DialogWrap? = null

        fillLogView.isChecked = CurveSegments.isLogFill(config)
        axisLogView.isChecked = CurveSegments.isLogAxis(config)

        // 解析一行:光照取整,亮度(%)换算成 0.1% 单位;无法解析返回 null
        fun parseRow(row: View): CurveSegments.Point? {
            val lux = row.findViewById<android.widget.EditText>(R.id.segment_lux).text.toString().trim().toDoubleOrNull()
            val percent = row.findViewById<android.widget.EditText>(R.id.segment_brightness).text.toString().trim().replace(',', '.').toDoubleOrNull()
            if (lux == null || percent == null) {
                return null
            }
            return CurveSegments.Point(Math.round(lux).toInt(), Math.round(percent * 10).toInt())
        }

        // 实时显示每一段的斜率
        fun refreshSlopes() {
            var previous: CurveSegments.Point? = null
            for (i in 0 until rowsView.childCount) {
                val row = rowsView.getChildAt(i)
                val current = parseRow(row)
                val last = previous
                row.findViewById<TextView>(R.id.segment_slope).text = if (i == 0) {
                    "起点"
                } else if (last != null && current != null && current.lux > last.lux) {
                    CurveSegments.slopeText(last, current)
                } else {
                    ""
                }
                if (current != null) {
                    previous = current
                }
            }
        }

        fun addRow(lux: String, percent: String) {
            val row = layoutInflater.inflate(R.layout.curve_segment_row, rowsView, false)
            val luxInput = row.findViewById<android.widget.EditText>(R.id.segment_lux)
            val brightnessInput = row.findViewById<android.widget.EditText>(R.id.segment_brightness)
            luxInput.setText(lux)
            brightnessInput.setText(percent)
            val watcher = object : android.text.TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {
                }

                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                }

                override fun afterTextChanged(s: android.text.Editable?) {
                    refreshSlopes()
                }
            }
            luxInput.addTextChangedListener(watcher)
            brightnessInput.addTextChangedListener(watcher)
            row.findViewById<View>(R.id.segment_remove).setOnClickListener {
                rowsView.removeView(row)
                refreshSlopes()
            }
            rowsView.addView(row)
            refreshSlopes()
        }

        fun fillRows(points: List<CurveSegments.Point>) {
            rowsView.removeAllViews()
            for (point in points) {
                addRow(point.lux.toString(), (point.brightness / 10.0).toString())
            }
        }

        // 按当前样本重新估算全部拐点(分段数最多 12,样本太少时按能分的最多段数)
        fun runEstimate(count: Int) {
            val points = CurveSegments.estimate(GlobalStatus.sampleData!!.getAllSamples(), count, fillLogView.isChecked)
            if (points.size < 2) {
                Toast.makeText(this, "样本太少,没法估算", Toast.LENGTH_SHORT).show()
            } else {
                countView.setText((points.size - 1).toString())
                fillRows(points)
            }
        }

        fun readCount(): Int {
            return (countView.text.toString().trim().toIntOrNull() ?: 5).coerceIn(1, 12)
        }

        // 打开时:有保存过的拐点就用它,没有就从当前样本估算 5 段
        val saved = CurveSegments.load(config)
        if (saved.size >= 2) {
            fillRows(saved)
            countView.setText((saved.size - 1).toString())
        } else {
            countView.setText("5")
            val initial = CurveSegments.estimate(GlobalStatus.sampleData!!.getAllSamples(), 5, fillLogView.isChecked)
            if (initial.size >= 2) {
                fillRows(initial)
                countView.setText((initial.size - 1).toString())
            } else {
                addRow("", "")
                addRow("", "")
            }
        }

        dialogView.findViewById<View>(R.id.segment_add_row).setOnClickListener {
            addRow("", "")
        }
        dialogView.findViewById<View>(R.id.segment_estimate).setOnClickListener {
            runEstimate(readCount())
        }
        dialogView.findViewById<View>(R.id.segment_count_minus).setOnClickListener {
            runEstimate(readCount() - 1)
        }
        dialogView.findViewById<View>(R.id.segment_count_plus).setOnClickListener {
            runEstimate(readCount() + 1)
        }
        axisLogView.setOnCheckedChangeListener { _, isChecked ->
            config.edit().putBoolean(CurveSegments.KEY_LOG_AXIS, isChecked).apply()
            sample_chart.invalidate()
        }
        dialogView.findViewById<View>(R.id.segment_cancel).setOnClickListener {
            segmentDialog?.dismiss()
        }
        dialogView.findViewById<View>(R.id.segment_apply).setOnClickListener {
            val parsed = ArrayList<CurveSegments.Point>()
            var invalid = false
            for (i in 0 until rowsView.childCount) {
                val row = rowsView.getChildAt(i)
                val luxText = row.findViewById<android.widget.EditText>(R.id.segment_lux).text.toString().trim()
                val brightnessText = row.findViewById<android.widget.EditText>(R.id.segment_brightness).text.toString().trim()
                if (luxText.isEmpty() && brightnessText.isEmpty()) {
                    continue
                }
                val point = parseRow(row)
                if (point == null) {
                    invalid = true
                } else {
                    parsed.add(point)
                }
            }
            val points = parsed.sortedBy { it.lux }
            val error = if (invalid) "有拐点的光照或亮度不是数字" else CurveSegments.validate(points)
            if (error != null) {
                Toast.makeText(this, error, Toast.LENGTH_LONG).show()
            } else {
                val generated = CurveSegments.generate(points, fillLogView.isChecked)
                GlobalStatus.sampleData!!.replaceRange(points.first().lux, points.last().lux, generated)
                CurveSegments.save(config, points)
                config.edit().putBoolean(CurveSegments.KEY_LOG_FILL, fillLogView.isChecked).apply()
                hasChange = true
                updateChart()
                Toast.makeText(this, "已生成 " + generated.size + " 个样本点", Toast.LENGTH_SHORT).show()
                segmentDialog?.dismiss()
            }
        }

        val shownDialog = DialogHelper.customDialog(this, dialogView)
        segmentDialog = shownDialog
        // 打开时不要自动弹出键盘;弹出键盘时窗口整体缩小,避免挡住输入框
        shownDialog.dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN or WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        dialogView.isFocusableInTouchMode = true
        dialogView.requestFocus()
    }

    private fun restartFilter() {
        GlobalStatus.filterClose?.run()
        GlobalStatus.filterOpen?.run()
    }

    override fun onPause() {
        commitScreenLightInput()
        filterClose()
        if (hasChange) {
            GlobalStatus.sampleData!!.saveConfig(applicationContext)
        }
        if (alertDialog != null) {
            alertDialog!!.dismiss()
        }
        super.onPause()
    }

    /**
     * 选择滤镜颜色
     */
    private fun openColorPicker() {
        val view: View = layoutInflater.inflate(R.layout.filter_color_picker, null)
        val currentColor: Int = GlobalStatus.sampleData!!.getFilterColor()
        val alphaBar = view.findViewById<SeekBar>(R.id.color_alpha)
        val redBar = view.findViewById<SeekBar>(R.id.color_red)
        val greenBar = view.findViewById<SeekBar>(R.id.color_green)
        val blueBar = view.findViewById<SeekBar>(R.id.color_blue)
        val colorPreview = view.findViewById<Button>(R.id.color_preview)
        alphaBar.progress = Color.alpha(currentColor)
        redBar.progress = Color.red(currentColor)
        greenBar.progress = Color.green(currentColor)
        blueBar.progress = Color.blue(currentColor)
        colorPreview.setBackgroundColor(currentColor)
        val listener: OnSeekBarChangeListener = object : OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar, progress: Int, fromUser: Boolean) {
                val color = Color.argb(alphaBar.progress, redBar.progress, greenBar.progress, blueBar.progress)
                colorPreview.setBackgroundColor(color)
            }

            override fun onStartTrackingTouch(seekBar: SeekBar) {}
            override fun onStopTrackingTouch(seekBar: SeekBar) {}
        }
        alphaBar.setOnSeekBarChangeListener(listener)
        redBar.setOnSeekBarChangeListener(listener)
        greenBar.setOnSeekBarChangeListener(listener)
        blueBar.setOnSeekBarChangeListener(listener)
        DialogHelper.confirm(this,
                getString(R.string.choose_color),
                "",
                view,
                {
                    val color = Color.argb(alphaBar.progress, redBar.progress, greenBar.progress, blueBar.progress)
                    GlobalStatus.sampleData!!.setFilterColor(color)
                    val filterView = filterPopup?.findViewById<FilterView>(R.id.filter_view)
                    filterView?.setFilterColor(redBar.progress, greenBar.progress, blueBar.progress)
                    setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())
                })
    }

    protected fun setViewBackground(view: View, color: Int) {
        val drawable = GradientDrawable()
        drawable.shape = GradientDrawable.RECTANGLE
        drawable.gradientType = GradientDrawable.RECTANGLE
        drawable.cornerRadius = UITools.dp2px(this, 15F).toFloat()
        drawable.setColor(color)
        drawable.setStroke(2, -0x777778)
        view.background = drawable
    }

    /**
     * 打开样本创建界面
     */
    private fun openSampleCreate() {
        hasChange = true
        val dialogView = layoutInflater.inflate(R.layout.sample_edit, null)
        val lightSensorManager = LightSensorManager()
        val sampleLuxView = dialogView.findViewById<SeekBar>(R.id.sample_lux)
        val sampleLuxValueView = dialogView.findViewById<TextView>(R.id.sample_lux_text)
        val sampleBrightness = dialogView.findViewById<SeekBar>(R.id.sample_brightness)
        val sampleBrightnessText = dialogView.findViewById<TextView>(R.id.sample_brightness_text)
        val filterLight = dialogView.findViewById<TextView>(R.id.filter_light)
        val filterAlpha = dialogView.findViewById<TextView>(R.id.filter_alpha)
        var currentLux = -1f

        // ---- 数字输入:点右侧的数字可以直接输入,点键盘的"完成"或点其它控件后生效 ----
        var inputFinished = false
        val inputMethodManager = getSystemService(Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager

        // 环境光照:整数 lux
        fun commitLuxInput() {
            if (inputFinished) {
                return
            }
            val value = sampleLuxValueView.text.toString().trim().toDoubleOrNull()?.let { Math.round(it).toInt() }
            if (value != null && value >= 0 && value != sampleLuxView.progress) {
                if (value > sampleLuxView.max) {
                    sampleLuxView.max = value
                }
                // 和拖动滑块一样,屏幕亮度会按样本曲线跟着变
                sampleLuxView.progress = value
            }
            // 输入无效时恢复显示
            sampleLuxValueView.text = sampleLuxView.progress.toString()
        }

        // 屏幕亮度:百分比,最多一位小数(滑块的单位是 0.1%)
        fun commitBrightnessInput() {
            if (inputFinished) {
                return
            }
            val percent = sampleBrightnessText.text.toString().trim().replace(',', '.').toDoubleOrNull()
            if (percent != null) {
                var value = Math.round(percent * 10).toInt()
                if (value < 1) {
                    value = 1
                }
                if (value > sampleBrightness.max) {
                    value = sampleBrightness.max
                }
                if (value != sampleBrightness.progress) {
                    sampleBrightness.progress = value
                }
            }
            sampleBrightnessText.text = (sampleBrightness.progress / 10.0).toString()
        }

        sampleLuxValueView.setOnFocusChangeListener { _, hasFocus ->
            if (!hasFocus) {
                commitLuxInput()
            }
        }
        sampleBrightnessText.setOnFocusChangeListener { _, hasFocus ->
            if (!hasFocus) {
                commitBrightnessInput()
            }
        }
        val onInputDone = android.widget.TextView.OnEditorActionListener { _, actionId, _ ->
            if (actionId == android.view.inputmethod.EditorInfo.IME_ACTION_DONE) {
                commitLuxInput()
                commitBrightnessInput()
                // 让输入框失去焦点并收起键盘
                dialogView.requestFocus()
                inputMethodManager.hideSoftInputFromWindow(dialogView.windowToken, 0)
                true
            } else {
                false
            }
        }
        sampleLuxValueView.setOnEditorActionListener(onInputDone)
        sampleBrightnessText.setOnEditorActionListener(onInputDone)

        alertDialog = DialogHelper.customDialog(this, dialogView).setCancelable(false)

        // 打开对话框时不要自动弹出键盘;弹出键盘时窗口整体上移,避免挡住输入框
        alertDialog!!.dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN or WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN)
        dialogView.isFocusableInTouchMode = true
        dialogView.requestFocus()

        dialogView.findViewById<View>(R.id.sample_edit_cancel).setOnClickListener {
            // GlobalStatus.sampleData!!.removeSample(sampleBrightness.progress)
            inputFinished = true
            alertDialog!!.dismiss()
        }

        dialogView.findViewById<View>(R.id.sample_save).setOnClickListener {
            // 保存前先让已输入但还没生效的数字生效
            commitLuxInput()
            commitBrightnessInput()
            inputFinished = true
            GlobalStatus.sampleData!!.replaceSample(sampleLuxView.progress, sampleBrightness.progress)

            alertDialog!!.dismiss()
        }
        alertDialog!!.setOnDismissListener {
            inputFinished = true
            lightSensorManager.stop()
            filterClose()
            updateChart()
            alertDialog = null
        }
        val currentLuxView = dialogView.findViewById<TextView>(R.id.sample_edit_brightness)

        lightSensorManager.start(this, object : SensorEventListener {
            override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {
            }

            override fun onSensorChanged(event: SensorEvent?) {
                if (event != null && event.values.size > 0) {
                    // 获取光线强度
                    val lux = event.values[0]
                    currentLuxView.text = String.format("%.1f", lux)
                    if (currentLux < 0) {
                        sampleLuxValueView.text = lux.toString()
                        if (lux > sampleLuxView.max) {
                            sampleLuxView.max = lux.toInt()
                        }
                        sampleLuxView.progress = lux.toInt()

                        // 初始亮度和拖动环境光照滑块时保持一致:取样本曲线在这个光照下的亮度
                        // (不含亮度微调、夜间模式,否则会和样本曲线对不上)
                        GlobalStatus.sampleData!!.getVitualSample(sampleLuxView.progress)?.run {
                            sampleBrightness.progress = this
                            sampleBrightnessText.text = (this / 10.0).toString()
                            filterUpdate(this)

                            filterLight.text = (GlobalStatus.currentFilterBrightness / 10f).toString() + "%"
                            filterAlpha.text = ((GlobalStatus.currentFilterAlpah * 1000 / FilterViewConfig.FILTER_MAX_ALPHA).toInt() / 10.0).toString() + "%"
                        }
                    }
                    currentLux = lux
                }
            }
        })

        sampleLuxView.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                sampleLuxValueView.text = progress.toString()
                val sample = GlobalStatus.sampleData!!.getVitualSample(progress)
                if (sample != null) {
                    sampleBrightness.progress = sample
                    sampleBrightnessText.text = (sample / 10.0).toString()
                }
            }
        })
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            sampleBrightness.min = 1
        }

        sampleBrightness.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                filterUpdate(progress)

                sampleBrightnessText.text = (progress / 10.0).toString()

                filterLight.text = (GlobalStatus.currentFilterBrightness / 10f).toString() + "%"
                filterAlpha.text = ((GlobalStatus.currentFilterAlpah * 1000 / FilterViewConfig.FILTER_MAX_ALPHA).toInt() / 10.0).toString() + "%"
            }
        })
        dialogView.findViewById<View>(R.id.sample_edit_applay).setOnClickListener {
            val lux = Math.round(currentLux)
            sampleLuxValueView.text = lux.toString()
            if (lux > sampleLuxView.max) {
                sampleLuxView.max = (lux + 1)
            }
            sampleLuxView.progress = lux
        }
        dialogView.findViewById<View>(R.id.sample_edit_minus).setOnClickListener {
            if (sampleLuxView.progress > 0) {
                sampleLuxView.progress -= 1
            }
        }
        dialogView.findViewById<View>(R.id.sample_edit_plus).setOnClickListener {
            if (sampleLuxView.progress < sampleLuxView.max) {
                sampleLuxView.progress += 1
            }
        }
        dialogView.findViewById<View>(R.id.sample_edit_alpha_minus).setOnClickListener {
            if (sampleBrightness.progress > 0) {
                sampleBrightness.progress -= 1
            }
        }
        dialogView.findViewById<View>(R.id.sample_edit_alpha_plus).setOnClickListener {
            if (sampleBrightness.progress < sampleLuxView.max) {
                sampleBrightness.progress += 1
            }
        }

        // 点滑块和加减按钮时,先收起键盘并让输入框失去焦点(已输入的数字会先生效)
        val leaveInputOnTouch = View.OnTouchListener { _, event ->
            if (event.action == android.view.MotionEvent.ACTION_DOWN) {
                dialogView.requestFocus()
                inputMethodManager.hideSoftInputFromWindow(dialogView.windowToken, 0)
            }
            false
        }
        listOf(R.id.sample_lux, R.id.sample_brightness, R.id.sample_edit_minus, R.id.sample_edit_plus, R.id.sample_edit_alpha_minus, R.id.sample_edit_alpha_plus).forEach {
            dialogView.findViewById<View>(it).setOnTouchListener(leaveInputOnTouch)
        }
    }
}
