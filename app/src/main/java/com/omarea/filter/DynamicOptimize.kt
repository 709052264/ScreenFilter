package com.omarea.filter

import android.content.SharedPreferences
import java.util.*

class DynamicOptimize {
    companion object {
        /**
         * 亮度按相同比例变化时的倍数:(1 - baseDim) ^ strength。
         * 只在"屏幕最低亮度"小于 1000(用硬件亮度调光)时使用;纯滤镜模式按滤镜浓度调整,见 nightBrightness。
         * 强度 100% 时等于 1 - baseDim(和以前一致),0% 时为 1,永远不会降到 0。
         */
        fun nightMultiplier(baseDim: Double, strength: Double): Double {
            val base = (1.0 - baseDim).coerceIn(0.0, 1.0)
            if (base >= 1.0) {
                return 1.0
            }
            return Math.pow(base, strength.coerceAtLeast(0.0))
        }

        /** 按 nightMultiplier 算出的实际压暗幅度(0 ~ 1),只用于界面显示 */
        fun effectiveDim(baseDim: Double, strength: Double): Double {
            return 1.0 - nightMultiplier(baseDim, strength)
        }
    }

    private val enableLuxOptimize = false
    private fun luxOptimization(lux: Float): Float {
        if (!enableLuxOptimize) {
            return lux
        }

        val calendar = Calendar.getInstance()
        val hour = calendar.get(Calendar.HOUR_OF_DAY)
        // 日间传感器数值补偿
        if (hour in 7..20) {
            if (lux <= 2f) {
                // 不在深夜时段，且光线传感器数值小于2，返回2，避免正常使用时间误入暗光模式，导致屏幕太暗
                return 2f
            }
        } else if (lux < 1f) {
            return 0f
        }

        return lux
    }

    private val nightTime = 20 * 60 + 50 // 夜晚时间 20:50
    private val lateNightTime = 22 * 60 // 深夜时间 22:00
    private val morningTime = 7 * 60 + 30 // 早晨 7:30
    private val dawnTime = 6 * 60 // 黎明 6：00
    private fun brightnessOptimization(): Double {
        var offsetValue: Double = 0.toDouble()
        val calendar = Calendar.getInstance()
        val value = calendar.get(Calendar.HOUR_OF_DAY) * 60 + calendar.get(Calendar.MINUTE)

        // 在深夜光线极暗的情况下
        if (value >= nightTime || value < morningTime) {
            if (value >= nightTime) {
                offsetValue -= ((value - nightTime) / 10.0 / 23) // 24:00 - 20:30 = 210 , 210 / 10.0 / 23 ≈ 0.9
            } else if (value < dawnTime) {
                offsetValue -= 0.9
            } else if (value < morningTime) {
                offsetValue -= ((morningTime - value) / 10.0 / 10) // 7:30 - 6:00 = 90 , 90 / 10.0 / 10 ≈ 0.9
            }
        }

        return offsetValue * 0.7
    }

    /**
     * 夜间模式现在的压暗幅度(没有压暗时为 0):开启了时间段时是固定力度,否则按内置夜间曲线(最深约 0.63)。
     * 只用于界面显示状态。
     */
    fun getNightCurveStrength(config: SharedPreferences): Double {
        return if (NightScheduleConfig.isEnabled(config)) {
            NightScheduleConfig.FIXED_OFFSET
        } else {
            -brightnessOptimization()
        }
    }

    private fun clampBrightness(value: Int): Int {
        return value.coerceIn(FilterViewConfig.FILTER_BRIGHTNESS_MIN, FilterViewConfig.FILTER_BRIGHTNESS_MAX)
    }

    // 夜间模式在强度 100% 时的压暗幅度:开启了时间段是固定值,否则按内置夜间曲线
    private fun currentBaseDim(config: SharedPreferences): Double {
        return if (NightScheduleConfig.isEnabled(config)) {
            NightScheduleConfig.FIXED_OFFSET
        } else {
            -brightnessOptimization()
        }
    }

    /**
     * 找到滤镜浓度最接近 target 的亮度值。
     * 亮度越大浓度越小,所以可以用二分查找。
     */
    private fun brightnessForAlpha(filterSample: FilterSample, target: Double): Int {
        var low = FilterViewConfig.FILTER_BRIGHTNESS_MIN
        var high = FilterViewConfig.FILTER_BRIGHTNESS_MAX
        while (low < high) {
            val mid = (low + high) / 2
            if ((filterSample.getFilterAlpha(mid) ?: 0) <= target) {
                high = mid
            } else {
                low = mid + 1
            }
        }
        if (low > FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
            val before = (filterSample.getFilterAlpha(low - 1) ?: 0).toDouble()
            val current = (filterSample.getFilterAlpha(low) ?: 0).toDouble()
            if (Math.abs(before - target) < Math.abs(current - target)) {
                return low - 1
            }
        }
        return low
    }

    // 夜间模式的计算结果:brightness 是要设置的亮度值;
    // alpha 不为 null 时,表示滤镜浓度要用这个精确值(0~1000),因为整数亮度值在低亮度时太粗,凑不出均匀的浓度
    private class NightResult(val brightness: Int, val alpha: Int?)

    /**
     * 夜间模式按强度调整后的最终结果。
     *
     * 以前是亮度 × (1 - 压暗幅度 × 强度):亮度到滤镜浓度之间是很不均匀的曲线,
     * 强度超过约 159% 时结果小于 0 被夹到最低亮度(160%~200% 全一样),
     * 中间每调一格界面上的滤镜浓度变化也忽大忽小。
     *
     * 现在在滤镜浓度上线性调整:设"没有夜间模式"的浓度为 A0,"强度 100%"的浓度为 A1,
     * 强度 s 时的浓度 = A0 + (A1 - A0) × s。
     * 所以 100% 和以前完全一致,0% 不压暗,50% 是夜间模式增加浓度的一半,200% 是两倍
     * (浓度到达滤镜能达到的最大值之后不会再增加)。
     */
    private fun nightBrightness(sampleValue: Int, baseDim: Double, strength: Double, staticOffset: Double): NightResult {
        val staticAdd = FilterViewConfig.FILTER_BRIGHTNESS_MAX * staticOffset
        val none = clampBrightness((sampleValue + staticAdd).toInt())
        if (baseDim <= 0.0 || strength <= 0.0) {
            return NightResult(none, null)
        }
        val full = clampBrightness((sampleValue * (1.0 - baseDim) + staticAdd).toInt())
        if (strength == 1.0) {
            return NightResult(full, null)
        }

        if (GlobalStatus.sampleData?.getScreenMinLight() == FilterViewConfig.FILTER_BRIGHTNESS_MAX) {
            // 纯滤镜模式:亮度只通过滤镜浓度体现,按浓度线性调整
            val filterSample = FilterSample()
            val alphaNone = filterSample.getFilterAlpha(none)
            val alphaFull = filterSample.getFilterAlpha(full)
            val alphaMax = filterSample.getFilterAlpha(FilterViewConfig.FILTER_BRIGHTNESS_MIN)
            if (alphaNone != null && alphaFull != null && alphaMax != null) {
                val target = (alphaNone + (alphaFull - alphaNone) * strength).coerceIn(0.0, alphaMax.toDouble())
                return NightResult(brightnessForAlpha(filterSample, target), Math.round(target).toInt())
            }
        }
        // 用硬件亮度调光的模式:亮度本身就是线性的,按相同比例变化
        return NightResult(clampBrightness((sampleValue * nightMultiplier(baseDim, strength) + staticAdd).toInt()), null)
    }

    /**
     * 界面显示用:当前光照下,夜间模式关闭 / 按当前强度开启时的滤镜浓度(0~100)。
     * 只有"屏幕最低亮度 = 1000"(纯滤镜模式)才能用浓度表示,其它情况返回 null。
     */
    fun nightDensity(lux: Float, config: SharedPreferences): Pair<Double, Double>? {
        if (GlobalStatus.sampleData?.getScreenMinLight() != FilterViewConfig.FILTER_BRIGHTNESS_MAX) {
            return null
        }
        val luxValue = if (lux < 0) 0f else lux
        val sampleValue = GlobalStatus.sampleData?.getVitualSample(luxOptimization(luxValue)) ?: return null
        val staticOffset = currentStaticOffset(luxValue, config)

        val filterSample = FilterSample()
        val none = nightBrightness(sampleValue, 0.0, 1.0, staticOffset)
        val withNight = nightBrightness(sampleValue, currentBaseDim(config), NightScheduleConfig.getStrength(config), staticOffset)
        val alphaNone = none.alpha ?: filterSample.getFilterAlpha(none.brightness) ?: return null
        val alphaNight = withNight.alpha ?: filterSample.getFilterAlpha(withNight.brightness) ?: return null
        return Pair(alphaNone / 10.0, alphaNight / 10.0)
    }

    // 亮度微调:环境光超过上限时不再微调(按 0% 计算)
    private fun currentStaticOffset(luxValue: Float, config: SharedPreferences): Double {
        val limit = config.getFloat(SpfConfig.BRIGTHNESS_OFFSET_LIMIT, SpfConfig.BRIGTHNESS_OFFSET_LIMIT_DEFAULT)
        if (limit >= 0 && luxValue > limit) {
            return 0.0
        }
        return config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) / 100.0
    }

    fun optimizedBrightness(lux: Float, config: SharedPreferences): Int? {
        val luxValue = if (lux < 0) 0f else lux
        val optimizedLux = luxOptimization(luxValue)

        // 亮度微调
        val staticOffset = currentStaticOffset(luxValue, config)
        var nightActive = false

        // 夜间微调
        if (config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)) {
            val dynamicOptimizeLux = config.getFloat(SpfConfig.DYNAMIC_OPTIMIZE_LIMIT, SpfConfig.DYNAMIC_OPTIMIZE_LIMIT_DEFAULT)
            nightActive = luxValue <= dynamicOptimizeLux
        }

        val sampleValue = GlobalStatus.sampleData?.getVitualSample(optimizedLux)
        sampleValue?.run {
            // 开启了时间段:夜间模式的开关就代表"在时间段内",效果在整个时间段内固定,不再按内置的时间曲线变化
            val baseDim = if (nightActive) currentBaseDim(config) else 0.0
            val result = nightBrightness(sampleValue, baseDim, NightScheduleConfig.getStrength(config), staticOffset)
            // 把精确的滤镜浓度交给 FilterViewManager,它会在目标亮度上使用这个浓度
            GlobalStatus.alphaOverride = result.alpha?.let { Pair(result.brightness, it) }
            return result.brightness
        }
        return null
    }
}
