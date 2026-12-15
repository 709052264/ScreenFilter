package com.omarea.filter

import android.content.SharedPreferences
import java.util.Calendar
import java.util.Locale

/**
 * 夜间模式的时间段。
 *
 * 开启后,"夜间模式"只在 [开始, 结束) 这个时间段内生效(可以跨过午夜,例如 23:00 到 06:00),
 * 进入和结束时在 RAMP_MINUTES 分钟内逐渐过渡,避免亮度突然跳变。
 * 没开启时仍使用 DynamicOptimize 里原来的默认规则。
 * 设置保存在 SpfConfig.FILTER_SPF 里,所以"备份所有设置"也会一起备份。
 */
object NightScheduleConfig {
    const val KEY_ENABLED = "night_schedule_enabled"
    const val KEY_START = "night_schedule_start" // 从 0 点开始的分钟数
    const val KEY_END = "night_schedule_end"

    const val DEFAULT_START = 23 * 60
    const val DEFAULT_END = 6 * 60

    // 时间段内最深处的偏移系数,和原来默认夜间曲线最深处(-0.9)一致
    private const val MAX_OFFSET = 0.9

    // 进入 / 结束时间段时的渐变时长(分钟)
    private const val RAMP_MINUTES = 30

    fun isEnabled(config: SharedPreferences): Boolean {
        return config.getBoolean(KEY_ENABLED, false)
    }

    fun setEnabled(config: SharedPreferences, enabled: Boolean) {
        config.edit().putBoolean(KEY_ENABLED, enabled).apply()
    }

    fun getStart(config: SharedPreferences): Int {
        return config.getInt(KEY_START, DEFAULT_START).coerceIn(0, 24 * 60 - 1)
    }

    fun getEnd(config: SharedPreferences): Int {
        return config.getInt(KEY_END, DEFAULT_END).coerceIn(0, 24 * 60 - 1)
    }

    fun setStart(config: SharedPreferences, minutes: Int) {
        config.edit().putInt(KEY_START, minutes.coerceIn(0, 24 * 60 - 1)).apply()
    }

    fun setEnd(config: SharedPreferences, minutes: Int) {
        config.edit().putInt(KEY_END, minutes.coerceIn(0, 24 * 60 - 1)).apply()
    }

    fun formatTime(minutes: Int): String {
        return String.format(Locale.US, "%02d:%02d", minutes / 60, minutes % 60)
    }

    private fun currentMinutes(): Int {
        val calendar = Calendar.getInstance()
        return calendar.get(Calendar.HOUR_OF_DAY) * 60 + calendar.get(Calendar.MINUTE)
    }

    /**
     * 当前时间对应的偏移系数:时间段外为 0;
     * 进入时间段后在 RAMP_MINUTES 分钟内逐渐加深到 -MAX_OFFSET,临近结束时再逐渐回到 0。
     */
    fun getOffset(config: SharedPreferences, nowMinutes: Int = currentMinutes()): Double {
        val start = getStart(config)
        val end = getEnd(config)
        if (start == end) {
            return 0.0 // 开始和结束相同,视为没有设置时间段
        }
        val length = (end - start + 24 * 60) % (24 * 60) // 时间段长度(分钟),可以跨午夜
        val elapsed = (nowMinutes - start + 24 * 60) % (24 * 60) // 已经过去多久
        if (elapsed >= length) {
            return 0.0
        }
        val ramp = maxOf(1, minOf(RAMP_MINUTES, length / 2))
        val fade = minOf(elapsed, length - elapsed, ramp)
        return -MAX_OFFSET * fade / ramp
    }
}
