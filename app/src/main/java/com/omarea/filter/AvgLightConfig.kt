package com.omarea.filter

import android.content.SharedPreferences

/**
 * "平均环境光"的时长(秒)。
 * 光线传感器的读数会取最近这段时间的平均值,再换算成滤镜浓度:
 * 时间越长越平稳、对光线变化的响应越慢。
 * 设置保存在 SpfConfig.FILTER_SPF 里,所以"备份所有设置"也会一起备份。
 */
object AvgLightConfig {
    const val KEY = "avg_light_seconds"

    // 默认 8 秒:和原来代码里写死的 8000 毫秒一致,升级后行为不变
    const val DEFAULT_SECONDS = 8
    const val MIN_SECONDS = 2
    const val MAX_SECONDS = 30

    fun getSeconds(config: SharedPreferences): Int {
        return config.getInt(KEY, DEFAULT_SECONDS).coerceIn(MIN_SECONDS, MAX_SECONDS)
    }

    fun setSeconds(config: SharedPreferences, seconds: Int) {
        config.edit().putInt(KEY, seconds.coerceIn(MIN_SECONDS, MAX_SECONDS)).apply()
    }

    /**
     * 平滑亮度的定时器每 2 秒触发一次,每隔这么多次才按平均值正常调整一次滤镜
     * (其余几次只响应环境光大幅提升)。8 秒 -> 4 次,和原来一致。
     */
    fun getPeriodTicks(seconds: Int): Int {
        return maxOf(1, (seconds + 1) / 2)
    }
}
