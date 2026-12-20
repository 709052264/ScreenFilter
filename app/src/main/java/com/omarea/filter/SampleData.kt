package com.omarea.filter

import android.content.Context
import android.graphics.Color
import android.os.Build
import android.util.Log
import com.omarea.shared.FileWrite
import org.json.JSONObject
import java.io.File
import java.nio.charset.Charset

/**
 * 样本数据
 */
class SampleData(private val context: Context) {
    // 样本数据（lux, Sample）
    private var samples = HashMap<Int, Int>()

    // 屏幕亮度低于此值时才开启滤镜功能
    private var screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX

    // 滤镜颜色
    private var filterColor: Int = Color.BLACK

    private var filterConfig = Build.PRODUCT + ".json"

    private val globalConfig = context.getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)

    init {
        this.readConfig()
    }

    private fun getOriginConfigObject(officialOnlay: Boolean): JSONObject {
        val customConfig = FileWrite.getPrivateFilePath(context, filterConfig)
        val configFile = if ((!officialOnlay) && File(customConfig).exists()) {
            File(customConfig).readBytes()
        } else {
            if (globalConfig.getInt(SpfConfig.TARGET_DEVICE, SpfConfig.TARGET_DEVICE_AMOLED) == SpfConfig.TARGET_DEVICE_AMOLED) {
                try {
                    context.assets.open("for_" + Build.PRODUCT + ".json").readBytes()
                } catch (ex: java.lang.Exception) {
                    context.assets.open("oled.json").readBytes()
                }
            } else {
                context.assets.open("lcd.json").readBytes()
            }
        }

        val jsonObject = JSONObject(String(configFile))

        return jsonObject
    }

    fun readConfig(officialOnlay: Boolean = false) {
        try {
            val jsonObject = getOriginConfigObject(officialOnlay)

            samples.clear()
            val samples = jsonObject.getJSONObject("samples")
            for (item in samples.keys()) {
                val lux = item.toInt()
                val filterAlpha = samples.getInt(item)

                if (this.samples.containsKey(lux)) {
                    this.samples.remove(lux)
                }
                this.samples.put(lux, filterAlpha)
            }
            if (jsonObject.has("screenMinLight") || jsonObject.has("screentMinLight")) { // 兼容以前拼写错误存储的数据(screentMinLight)
                var screenMinLight = jsonObject.getInt(if (jsonObject.has("screentMinLight")) "screentMinLight" else "screenMinLight")
                if (screenMinLight > FilterViewConfig.FILTER_BRIGHTNESS_MAX || screenMinLight < FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
                    screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
                }
                this.screenMinLight = screenMinLight
            } else {
                this.screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
            }
            if (jsonObject.has("filterColor")) {
                this.filterColor = jsonObject.getInt("filterColor")
            } else {
                this.filterColor = Color.BLACK
            }
            if (officialOnlay) {
                /*
                // Xiaomi MIX3、CC9、CC9(Meitu)、M9、K20 Pro
                if (Build.PRODUCT == "perseus" || Build.PRODUCT == "pyxis" || Build.PRODUCT == "vela" || Build.PRODUCT == "cepheus" || Build.PRODUCT == "raphael") {
                    setScreenMinLight((FilterViewConfig.FILTER_BRIGHTNESS_MAX * 0.3).toInt())
                } else if (Build.PRODUCT == "tucana") { // Xiaomi CC9 Pro
                    setScreenMinLight((FilterViewConfig.FILTER_BRIGHTNESS_MAX * 0.7).toInt())
                }
                */

                val screenMinLightProp = (if (
                        globalConfig.getInt(SpfConfig.TARGET_DEVICE, SpfConfig.TARGET_DEVICE_AMOLED) == SpfConfig.TARGET_DEVICE_AMOLED &&
                        jsonObject.has("screenMinLightDC")
                ) {
                    "screenMinLightDC"
                } else {
                    "screenMinLight"
                })
                var screenMinLight = jsonObject.getInt(screenMinLightProp)
                if (screenMinLight > FilterViewConfig.FILTER_BRIGHTNESS_MAX || screenMinLight < FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
                    screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
                }
                this.screenMinLight = screenMinLight
            }
        } catch (ex: Exception) {
            samples.put(0, FilterViewConfig.FILTER_BRIGHTNESS_MIN)
            samples.put(10000, FilterViewConfig.FILTER_BRIGHTNESS_MAX)
        }
    }

    /**
     * 导出当前的样本数据(包括自定义的)。内容与应用自己保存的配置文件格式一致。
     */
    fun exportJson(): String {
        val sampleConfig = JSONObject()
        for (sample in samples) {
            sampleConfig.put(sample.key.toString(), sample.value)
        }
        val config = JSONObject()
        config.putOpt("samples", sampleConfig)
        config.put("screenMinLight", this.screenMinLight)
        config.put("filterColor", this.filterColor)
        return config.toString(2)
    }

    /**
     * 解析并校验要导入的 JSON,不会修改现有数据。格式不对时抛出异常。
     * 返回:(样本点, 屏幕最低亮度, 滤镜颜色)
     */
    private fun parseImport(jsonStr: String): Triple<HashMap<Int, Int>, Int, Int> {
        val jsonObject = JSONObject(jsonStr)
        val source = jsonObject.optJSONObject("samples")
                ?: throw IllegalArgumentException("文件里没有 samples 字段,可能不是样本数据文件")

        val newSamples = HashMap<Int, Int>()
        for (key in source.keys()) {
            val lux = key.trim().toIntOrNull()
                    ?: throw IllegalArgumentException("样本点的光照值不是整数:$key")
            if (lux < 0) {
                throw IllegalArgumentException("样本点的光照值不能为负数:$key")
            }
            val value = source.getInt(key)
            newSamples.put(lux, value.coerceIn(FilterViewConfig.FILTER_BRIGHTNESS_MIN, FilterViewConfig.FILTER_BRIGHTNESS_MAX))
        }
        if (newSamples.size < 2) {
            throw IllegalArgumentException("至少需要 2 个样本点")
        }

        var newMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
        val minLightKey = if (jsonObject.has("screenMinLight")) "screenMinLight" else "screentMinLight"
        if (jsonObject.has(minLightKey)) {
            val value = jsonObject.getInt(minLightKey)
            if (value <= FilterViewConfig.FILTER_BRIGHTNESS_MAX && value >= FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
                newMinLight = value
            }
        }
        val newColor = if (jsonObject.has("filterColor")) jsonObject.getInt("filterColor") else Color.BLACK
        return Triple(newSamples, newMinLight, newColor)
    }

    /**
     * 检查导入文件是否有效,返回其中的样本点数量。无效时抛出异常。
     */
    fun checkImportJson(jsonStr: String): Int {
        return parseImport(jsonStr).first.size
    }

    /**
     * 导入样本数据(替换当前的全部样本、屏幕最低亮度和滤镜颜色)。
     * 格式不对时抛出异常,此时不会改动现有数据。
     */
    fun importJson(jsonStr: String) {
        val (newSamples, newMinLight, newColor) = parseImport(jsonStr)
        this.samples.clear()
        this.samples.putAll(newSamples)
        this.screenMinLight = newMinLight
        this.filterColor = newColor
    }

    fun saveConfig(context: Context) {
        val sampleConfig = JSONObject()
        for (sample in samples) {
            sampleConfig.put(sample.key.toString(), sample.value)
        }
        val config = JSONObject()
        config.putOpt("samples", sampleConfig)
        config.put("screenMinLight", this.screenMinLight)
        config.put("filterColor", this.filterColor)
        val jsonStr = config.toString(2)

        if (!FileWrite.writePrivateFile(jsonStr.toByteArray(Charset.defaultCharset()), filterConfig, context)) {
            Log.e("ScreenFilter", "存储样本失败！！！")
        }
    }

    /**
     * 添加样本数据
     */
    fun addSample(lux: Int, sample: Int) {
        // 查找现存样本中与新增样本冲突的旧样本
        val invalidSamples = samples.filter {
            (it.key >= lux && it.value <= sample) || (it.key <= lux && it.value >= sample)
        }
        invalidSamples.forEach {
            samples.remove(it.key)
        }

        if (!samples.containsKey(lux)) {
            samples.put(lux, sample)
        }
    }

    /**
     * 移除样本
     */
    fun removeSample(lux: Int) {
        if (samples.containsKey(lux)) {
            samples.remove(lux)
        }
    }

    /**
     * 替换样本
     */
    fun replaceSample(lux: Int, sample: Int) {
        removeSample(lux)
        addSample(lux, sample)
    }

    /**
     * 用一组新样本替换 [fromLux, toLux] 范围内的全部样本(曲线分段使用)。
     * 范围外与新样本冲突的旧样本(亮度没有保持从小到大)会被移除。
     */
    fun replaceRange(fromLux: Int, toLux: Int, newSamples: Map<Int, Int>) {
        if (newSamples.isEmpty()) {
            return
        }
        samples.keys.filter { it >= fromLux && it <= toLux }.forEach { samples.remove(it) }
        val sortedLux = newSamples.keys.sorted()
        val firstBrightness = newSamples[sortedLux.first()]!!
        val lastBrightness = newSamples[sortedLux.last()]!!
        samples.filter { (it.key < fromLux && it.value >= firstBrightness) || (it.key > toLux && it.value <= lastBrightness) }
                .keys.forEach { samples.remove(it) }
        samples.putAll(newSamples)
    }

    /**
     * 获取样本（）
     */
    fun getSample(lux: Int): Int {
        if (samples.containsKey(lux)) {
            return samples.get(lux) as Int
        }
        return -1
    }

    /**
     * 根据样本计算滤镜浓度和屏幕亮度
     * @param staticOffset 固定亮度增益 按总亮度的比例增加亮度
     * @param offsetpractical 按实际亮度的比例增加亮度
     */
    fun getFilterConfig(lux: Float, staticOffset: Double = 0.toDouble(), offsetpractical: Double = 0.toDouble()): FilterViewConfig {
        val sampleValue = getVitualSample(lux)
        if (sampleValue != null) {
            val brightness = ((sampleValue + (FilterViewConfig.FILTER_BRIGHTNESS_MAX * staticOffset)) * (1 + offsetpractical)).toInt()
            return FilterViewConfig.getConfigByBrightness(brightness, screenMinLight)
        }
        return FilterViewConfig.getDefault()
    }


    /**
     * 根据意图亮度百分比，获取滤镜配置
     */
    fun getFilterConfigByRatio(ratio: Float): FilterViewConfig {
        return FilterViewConfig.getConfigByRatio(ratio, screenMinLight)
    }

    /**
     * 根据意向屏幕亮度获取配置
     */
    fun getConfigByBrightness(brightness: Int): FilterViewConfig {
        return FilterViewConfig.getConfigByBrightness(brightness, screenMinLight)
    }

    fun getVitualSample(lux: Int): Int? {
        return getVitualSample(lux.toFloat())
    }

    /**
     * 获取虚拟样本，根据已有样本计算数值
     */
    fun getVitualSample(lux: Float): Int? {
        if (samples.size > 1) {
            var sampleValue = 0
            val intValue = lux.toInt()
            // 如果有现成的样本 直接获取样本值
            if (intValue.toFloat() == lux && samples.containsKey(intValue)) {
                sampleValue = samples.get(intValue) as Int
            } else {
                // 计算生成虚拟样本
                val keys = samples.keys.sorted()
                var rangeLeftLux = keys.first()
                var rangeRightLux = keys.last()

                if (lux < rangeLeftLux) {
                    return samples[rangeLeftLux]
                } else if (lux > rangeRightLux) {
                    return samples[rangeRightLux]
                } else {
                    for (sampleLux in keys) {
                        if (lux > sampleLux) {
                            rangeLeftLux = sampleLux
                        } else {
                            rangeRightLux = sampleLux
                            break
                        }
                    }
                    val rangeLeftBrightness = samples.get(rangeLeftLux)!!
                    val rangeRightBrightness = samples.get(rangeRightLux)!!
                    if (rangeLeftBrightness == rangeRightBrightness || rangeLeftLux == rangeRightLux) {
                        return rangeLeftBrightness
                    }
                    return rangeLeftBrightness + ((rangeRightBrightness - rangeLeftBrightness) * (lux - rangeLeftLux) / (rangeRightLux - rangeLeftLux)).toInt()
                }
            }
            return sampleValue
        }
        return null
    }

    /**
     * 获取所有样本
     */
    fun getAllSamples(): HashMap<Int, Int> {
        return this.samples
    }

    /**
     * 设置屏幕最低亮度百分比
     */
    fun getScreenMinLight(): Int {
        return screenMinLight
    }

    /**
     * 设置屏幕最低亮度百分比
     */
    fun setScreenMinLight(value: Int) {
        if (value > FilterViewConfig.FILTER_BRIGHTNESS_MAX) {
            this.screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
        } else if (value < FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
            this.screenMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MIN
        } else {
            this.screenMinLight = value
        }
    }

    fun setFilterColor(color: Int) {
        this.filterColor = color
    }

    fun getFilterColor(): Int {
        return filterColor
    }
}