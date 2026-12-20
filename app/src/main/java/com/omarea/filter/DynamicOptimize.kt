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

    // 夜间模式 / 亮度微调的计算结果:brightness 是要设置的亮度值;
    // alpha 不为 null 时,表示滤镜浓度要用这个精确值(0~1000),因为整数亮度值在低亮度时太粗,凑不出均匀的浓度
    private class NightResult(val brightness: Int, val alpha: Int?)

    /**
     * 统一的"暗度"刻度,单位和滤镜浓度一样(0~1000),越大越暗:
     * - 亮度低于"最低硬件亮度"时,硬件亮度固定在最低,靠滤镜变暗,暗度就是滤镜浓度
     *   (亮度相对最低硬件亮度的比例 -> 浓度,和 FilterViewConfig 的换算一致);
     * - 亮度达到或高于最低硬件亮度时,没有滤镜,暗度从 0 往负方向延伸(越亮越小),
     *   每单位亮度对应的暗度变化取浓度曲线的平均斜率,所以从硬件调光过渡到滤镜是连续的。
     * 在这个刻度上加减,滤镜浓度就是均匀变化的。
     */
    private class DarknessScale(private val filterSample: FilterSample, private val minLight: Int, private val slope: Double) {
        private fun alphaOf(ratio: Double): Double {
            return (filterSample.getFilterAlpha(ratio) ?: 0).toDouble()
        }

        // 亮度值对应的暗度
        fun darkness(brightness: Int): Double {
            val ratio = brightness.toDouble() / minLight
            return if (ratio < 1.0) alphaOf(ratio) else -(ratio - 1.0) * slope
        }

        // 亮度微调(屏幕总亮度的百分比,负数表示变暗)换算成暗度的变化
        fun offsetShift(staticOffset: Double): Double {
            return staticOffset * FilterViewConfig.FILTER_BRIGHTNESS_MAX / minLight * slope
        }

        // 暗度换回亮度值;滤镜起作用时同时给出精确的滤镜浓度
        fun toResult(darkness: Double): NightResult {
            val minBrightness = FilterViewConfig.FILTER_BRIGHTNESS_MIN
            val maxBrightness = FilterViewConfig.FILTER_BRIGHTNESS_MAX
            if (darkness <= 0.0) {
                val brightness = Math.round(minLight * (1.0 - darkness / slope)).toInt()
                return NightResult(brightness.coerceIn(minBrightness, maxBrightness), null)
            }
            val lowest = minBrightness.toDouble() / minLight
            if (darkness >= alphaOf(lowest)) {
                return NightResult(minBrightness, null)
            }
            // 滤镜浓度随亮度比例单调递减,二分查找浓度等于 darkness 的比例
            var low = lowest
            var high = 1.0
            for (i in 0 until 40) {
                val mid = (low + high) / 2
                if (alphaOf(mid) > darkness) {
                    low = mid
                } else {
                    high = mid
                }
            }
            val brightness = Math.round(high * minLight).toInt().coerceIn(minBrightness, minLight)
            return NightResult(brightness, Math.round(darkness).toInt())
        }
    }

    /**
     * 夜间模式强度 + 亮度微调之后的最终结果。
     *
     * 以前亮度微调是直接从屏幕亮度里减去几个百分点:样本亮度本来就很低时,
     * 稍微多调一点就减到负数被夹到最低亮度,滤镜浓度一下子到最大;夜间强度在"最低硬件亮度"小于 100% 时
     * 也只是把亮度按比例缩小。现在都在滤镜浓度上线性调整:
     *   暗度 = 没有夜间模式的暗度 + (强度 100% 的暗度 - 没有夜间模式的暗度) × 强度 - 亮度微调
     * 强度 100% 且没有亮度微调时,和以前完全一致;没有任何调整时原样返回。
     */
    private fun nightBrightness(sampleValue: Int, baseDim: Double, strength: Double, staticOffset: Double): NightResult {
        val maxBrightness = FilterViewConfig.FILTER_BRIGHTNESS_MAX
        val nightOn = baseDim > 0.0 && strength > 0.0
        val none = clampBrightness(sampleValue)
        if (!nightOn && staticOffset == 0.0) {
            return NightResult(none, null)
        }
        val full = clampBrightness((sampleValue * (1.0 - baseDim)).toInt())
        if (nightOn && staticOffset == 0.0 && strength == 1.0) {
            return NightResult(full, null)
        }

        val filterSample = FilterSample()
        val minLight = (GlobalStatus.sampleData?.getScreenMinLight() ?: maxBrightness).coerceIn(1, maxBrightness)
        val alphaLow = filterSample.getFilterAlpha(0.1)
        val alphaHigh = filterSample.getFilterAlpha(0.5)
        if (alphaLow == null || alphaHigh == null || alphaLow <= alphaHigh) {
            // 没有滤镜校准数据:退回亮度直接计算
            val multiplier = if (nightOn) nightMultiplier(baseDim, strength) else 1.0
            return NightResult(clampBrightness((sampleValue * multiplier + maxBrightness * staticOffset).toInt()), null)
        }
        val scale = DarknessScale(filterSample, minLight, (alphaLow - alphaHigh) / 0.4)
        val shift = scale.offsetShift(staticOffset)
        val darknessNone = scale.darkness(none) - shift
        if (!nightOn) {
            return scale.toResult(darknessNone)
        }
        val darknessFull = scale.darkness(full) - shift
        return scale.toResult(darknessNone + (darknessFull - darknessNone) * strength)
    }

    // 滤镜浓度(0~1000):有精确值用精确值,否则按亮度换算
    private fun densityOf(result: NightResult, minLight: Int, filterSample: FilterSample): Double {
        result.alpha?.let { return it.toDouble() }
        val ratio = result.brightness.toDouble() / minLight
        return if (ratio < 1.0) (filterSample.getFilterAlpha(ratio) ?: 0).toDouble() else 0.0
    }

    /**
     * 界面显示用:当前光照下,夜间模式关闭 / 按当前强度开启时的滤镜浓度(0~100)。
     * 两种情况都没有滤镜(只用硬件调光)时返回 null。
     */
    fun nightDensity(lux: Float, config: SharedPreferences): Pair<Double, Double>? {
        val luxValue = if (lux < 0) 0f else lux
        val sampleValue = GlobalStatus.sampleData?.getVitualSample(luxOptimization(luxValue)) ?: return null
        val staticOffset = currentStaticOffset(luxValue, config)

        val filterSample = FilterSample()
        val minLight = (GlobalStatus.sampleData?.getScreenMinLight() ?: FilterViewConfig.FILTER_BRIGHTNESS_MAX).coerceIn(1, FilterViewConfig.FILTER_BRIGHTNESS_MAX)
        val none = nightBrightness(sampleValue, 0.0, 1.0, staticOffset)
        val withNight = nightBrightness(sampleValue, currentBaseDim(config), NightScheduleConfig.getStrength(config), staticOffset)
        val alphaNone = densityOf(none, minLight, filterSample)
        val alphaNight = densityOf(withNight, minLight, filterSample)
        if (alphaNone <= 0.0 && alphaNight <= 0.0) {
            return null
        }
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
