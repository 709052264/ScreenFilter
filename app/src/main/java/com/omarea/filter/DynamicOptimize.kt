package com.omarea.filter

import android.content.SharedPreferences
import java.util.*

class DynamicOptimize {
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

    fun optimizedBrightness(lux: Float, config: SharedPreferences): Int? {
        val luxValue = if (lux < 0) 0f else lux
        val optimizedLux = luxOptimization(luxValue)

        // 亮度微调
        val staticOffset = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) / 100.0
        var offsetPractical = 0.0

        // 夜间微调
        if (config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)) {
            val dynamicOptimizeLux = config.getFloat(SpfConfig.DYNAMIC_OPTIMIZE_LIMIT, SpfConfig.DYNAMIC_OPTIMIZE_LIMIT_DEFAULT)
            if (luxValue <= dynamicOptimizeLux) {
                offsetPractical += if (NightScheduleConfig.isEnabled(config)) {
                    // 开启了时间段:夜间模式的开关就代表"在时间段内",效果在整个时间段内固定,不再按内置的时间曲线变化
                    -NightScheduleConfig.FIXED_OFFSET * NightScheduleConfig.getStrength(config)
                } else {
                    brightnessOptimization() * NightScheduleConfig.getStrength(config)
                }
            }
        }


        val sampleValue = GlobalStatus.sampleData?.getVitualSample(optimizedLux)
        sampleValue?.run {
            val value = (((sampleValue) * (1 + offsetPractical)) + (FilterViewConfig.FILTER_BRIGHTNESS_MAX * staticOffset)).toInt()

            return (if (value > FilterViewConfig.FILTER_BRIGHTNESS_MAX) {
                FilterViewConfig.FILTER_BRIGHTNESS_MAX
            } else if (value < FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
                FilterViewConfig.FILTER_BRIGHTNESS_MIN
            } else {
                value
            })
        }
        return null
    }
}
