package com.omarea.filter

import android.content.SharedPreferences
import java.util.Calendar
import java.util.Locale

/**
 * 夜间模式的"时间段"和"强度"设置。
 *
 * 时间段:开启后,到开始时间自动打开夜间模式(SpfConfig.DYNAMIC_OPTIMIZE),到结束时间自动关闭,
 * 主页上的夜间模式开关会同步变化。可以跨过午夜,例如 23:00 到 06:00。
 * 只在"到点"那一刻切换:时间段内你手动开关夜间模式,结果会保留到下一个时间点。
 *
 * 强度:夜间模式压暗幅度的倍数,100% 和原来的行为一致。
 *
 * 设置保存在 SpfConfig.FILTER_SPF 里,所以"备份所有设置"也会一起备份。
 */
object NightScheduleConfig {
    const val KEY_ENABLED = "night_schedule_enabled"
    const val KEY_START = "night_schedule_start" // 从 0 点开始的分钟数
    const val KEY_END = "night_schedule_end"
    const val KEY_STRENGTH = "night_strength_percent"

    // 上一次判断的结果:-1 未知(下次判断一定会执行切换),0 在时间段外,1 在时间段内
    private const val KEY_LAST_INSIDE = "night_schedule_last_inside"

    const val DEFAULT_START = 23 * 60
    const val DEFAULT_END = 6 * 60
    const val DEFAULT_STRENGTH = 100
    const val MAX_STRENGTH = 200

    // 开启了时间段之后,夜间模式的压暗幅度固定为这个值(和内置夜间曲线最深处一致:0.9 × 0.7)
    const val FIXED_OFFSET = 0.63

    private const val DAY_MINUTES = 24 * 60

    fun isEnabled(config: SharedPreferences): Boolean {
        return config.getBoolean(KEY_ENABLED, false)
    }

    fun setEnabled(config: SharedPreferences, enabled: Boolean) {
        // 重置"上一次判断",这样下一次判断会立刻按当前时间切换夜间模式
        config.edit().putBoolean(KEY_ENABLED, enabled).putInt(KEY_LAST_INSIDE, -1).apply()
    }

    fun getStart(config: SharedPreferences): Int {
        return config.getInt(KEY_START, DEFAULT_START).coerceIn(0, DAY_MINUTES - 1)
    }

    fun getEnd(config: SharedPreferences): Int {
        return config.getInt(KEY_END, DEFAULT_END).coerceIn(0, DAY_MINUTES - 1)
    }

    fun setStart(config: SharedPreferences, minutes: Int) {
        config.edit().putInt(KEY_START, minutes.coerceIn(0, DAY_MINUTES - 1)).putInt(KEY_LAST_INSIDE, -1).apply()
    }

    fun setEnd(config: SharedPreferences, minutes: Int) {
        config.edit().putInt(KEY_END, minutes.coerceIn(0, DAY_MINUTES - 1)).putInt(KEY_LAST_INSIDE, -1).apply()
    }

    /** 夜间模式强度(百分比,0~200,默认 100) */
    fun getStrengthPercent(config: SharedPreferences): Int {
        return config.getInt(KEY_STRENGTH, DEFAULT_STRENGTH).coerceIn(0, MAX_STRENGTH)
    }

    fun setStrengthPercent(config: SharedPreferences, percent: Int) {
        config.edit().putInt(KEY_STRENGTH, percent.coerceIn(0, MAX_STRENGTH)).apply()
    }

    /** 夜间模式强度的倍数(1.0 = 和原来一致) */
    fun getStrength(config: SharedPreferences): Double {
        return getStrengthPercent(config) / 100.0
    }

    fun formatTime(minutes: Int): String {
        return String.format(Locale.US, "%02d:%02d", minutes / 60, minutes % 60)
    }

    private fun currentMinutes(): Int {
        val calendar = Calendar.getInstance()
        return calendar.get(Calendar.HOUR_OF_DAY) * 60 + calendar.get(Calendar.MINUTE)
    }

    /** 现在是否在设置的时间段内(可以跨午夜;开始和结束相同视为没有时间段) */
    fun isInWindow(config: SharedPreferences, nowMinutes: Int = currentMinutes()): Boolean {
        val start = getStart(config)
        val end = getEnd(config)
        if (start == end) {
            return false
        }
        return if (start < end) {
            nowMinutes in start until end
        } else {
            nowMinutes >= start || nowMinutes < end
        }
    }

    /**
     * 按时间段判断一次:从"时间段外"进入"时间段内"时打开夜间模式,反过来则关闭。
     * 只有状态发生变化(或刚开启 / 改了时间)时才会写入,所以两次切换之间你手动开关的结果会被保留。
     * 只读写设置、开销很小,可以放在已有的定时器里反复调用。
     *
     * @return 夜间模式的开关是否因此发生了变化(为 true 时调用方需要刷新界面和滤镜)
     */
    fun checkSchedule(config: SharedPreferences, nowMinutes: Int = currentMinutes()): Boolean {
        if (!isEnabled(config)) {
            return false
        }
        val inside = isInWindow(config, nowMinutes)
        val insideValue = if (inside) 1 else 0
        if (config.getInt(KEY_LAST_INSIDE, -1) == insideValue) {
            return false
        }
        val before = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
        config.edit()
                .putBoolean(SpfConfig.DYNAMIC_OPTIMIZE, inside)
                .putInt(KEY_LAST_INSIDE, insideValue)
                .apply()
        return before != inside
    }
}
