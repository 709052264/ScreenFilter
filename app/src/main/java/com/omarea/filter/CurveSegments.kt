package com.omarea.filter

import android.content.SharedPreferences

/**
 * 曲线分段:用几个"拐点"(光照, 亮度)描述样本曲线。
 * 两个拐点之间是一段,段内的样本点按斜率自动均匀生成。
 * 亮度的单位和样本数据一样:0~1000,对应 0.1% ~ 100%。
 */
object CurveSegments {
    // 拐点,格式:"光照:亮度,光照:亮度,..."
    const val KEY_POINTS = "CURVE_SEGMENT_POINTS"

    // 每段按对数均匀生成(false 表示按直线均匀)
    const val KEY_LOG_FILL = "CURVE_SEGMENT_LOG_FILL"

    // 图表横轴用对数
    const val KEY_LOG_AXIS = "CURVE_CHART_LOG_AXIS"

    // 按对数生成时,每十倍光照生成多少个点
    private const val STEPS_PER_DECADE = 14

    class Point(val lux: Int, val brightness: Int)

    fun load(config: SharedPreferences): List<Point> {
        val result = ArrayList<Point>()
        val text = config.getString(KEY_POINTS, "") ?: ""
        for (item in text.split(",")) {
            val parts = item.split(":")
            if (parts.size != 2) {
                continue
            }
            val lux = parts[0].trim().toIntOrNull()
            val brightness = parts[1].trim().toIntOrNull()
            if (lux != null && brightness != null) {
                result.add(Point(lux, brightness))
            }
        }
        return result
    }

    fun save(config: SharedPreferences, points: List<Point>) {
        config.edit().putString(KEY_POINTS, points.joinToString(",") { "${it.lux}:${it.brightness}" }).apply()
    }

    fun isLogFill(config: SharedPreferences): Boolean {
        return config.getBoolean(KEY_LOG_FILL, true)
    }

    fun isLogAxis(config: SharedPreferences): Boolean {
        return config.getBoolean(KEY_LOG_AXIS, false)
    }

    /**
     * 光照在"横轴"上的位置:对数横轴用 log10(1 + 光照),直线横轴就是光照本身
     */
    fun axisValue(lux: Double, log: Boolean): Double {
        return if (log) Math.log10(1.0 + lux) else lux
    }

    /**
     * 检查拐点:光照、亮度都必须从小到大(样本数据要求亮度随光照严格递增)。没问题返回 null。
     */
    fun validate(points: List<Point>): String? {
        if (points.size < 2) {
            return "至少需要 2 个拐点"
        }
        for (i in points.indices) {
            val point = points[i]
            if (point.lux < 0) {
                return "光照不能小于 0"
            }
            if (point.brightness < 1 || point.brightness > 1000) {
                return "亮度要在 0.1% 到 100% 之间"
            }
            if (i > 0) {
                val previous = points[i - 1]
                if (point.lux <= previous.lux) {
                    return "光照必须从小到大:第 " + (i + 1) + " 个拐点的光照要大于前一个"
                }
                if (point.brightness <= previous.brightness) {
                    return "亮度必须从小到大:第 " + (i + 1) + " 个拐点的亮度要大于前一个"
                }
            }
        }
        return null
    }

    // 一段里面(不含两端)要生成的光照值
    private fun interiorLuxes(startLux: Int, endLux: Int, logFill: Boolean): List<Int> {
        val result = ArrayList<Int>()
        if (endLux - startLux < 2) {
            return result
        }
        if (logFill) {
            val decades = Math.log10((1.0 + endLux) / (1.0 + startLux))
            val steps = Math.max(2, Math.ceil(decades * STEPS_PER_DECADE).toInt())
            for (k in 1 until steps) {
                val lux = Math.round((1.0 + startLux) * Math.pow((1.0 + endLux) / (1.0 + startLux), k.toDouble() / steps) - 1.0).toInt()
                if (lux > startLux && lux < endLux && (result.isEmpty() || lux > result[result.size - 1])) {
                    result.add(lux)
                }
            }
        } else {
            val steps = Math.min(10, endLux - startLux)
            for (k in 1 until steps) {
                val lux = startLux + Math.round((endLux - startLux).toDouble() * k / steps).toInt()
                if (lux > startLux && lux < endLux && (result.isEmpty() || lux > result[result.size - 1])) {
                    result.add(lux)
                }
            }
        }
        return result
    }

    /**
     * 按拐点生成样本:拐点本身保持精确,两个拐点之间按斜率均匀生成
     * (按对数:光照每升高相同的倍数,亮度增加相同的幅度;按直线:光照每增加相同的数值,亮度增加相同的幅度)。
     * 样本数据要求亮度随光照严格递增,所以亮度取整后重复的点会被省略。
     */
    fun generate(points: List<Point>, logFill: Boolean): Map<Int, Int> {
        val luxes = ArrayList<Int>()
        val brightnesses = ArrayList<Int>()
        luxes.add(points[0].lux)
        brightnesses.add(points[0].brightness)
        for (i in 0 until points.size - 1) {
            val a = points[i]
            val b = points[i + 1]
            val axisA = axisValue(a.lux.toDouble(), logFill)
            val axisB = axisValue(b.lux.toDouble(), logFill)
            for (lux in interiorLuxes(a.lux, b.lux, logFill)) {
                val t = (axisValue(lux.toDouble(), logFill) - axisA) / (axisB - axisA)
                val brightness = Math.round(a.brightness + (b.brightness - a.brightness) * t).toInt()
                if (lux > luxes[luxes.size - 1] && brightness > brightnesses[brightnesses.size - 1]) {
                    luxes.add(lux)
                    brightnesses.add(brightness)
                }
            }
            // 拐点必须精确保留:去掉亮度已经不低于它的中间点
            while (brightnesses.size > 1 && brightnesses[brightnesses.size - 1] >= b.brightness) {
                luxes.removeAt(luxes.size - 1)
                brightnesses.removeAt(brightnesses.size - 1)
            }
            luxes.add(b.lux)
            brightnesses.add(b.brightness)
        }
        val result = java.util.TreeMap<Int, Int>()
        for (i in luxes.indices) {
            result[luxes[i]] = brightnesses[i]
        }
        return result
    }

    /**
     * 从现有样本估算拐点:在样本点里选出 segmentCount + 1 个点作拐点,
     * 让这些拐点连成的直线(按对数或按直线)和全部样本点的误差最小。
     */
    fun estimate(samples: Map<Int, Int>, segmentCount: Int, logFill: Boolean): List<Point> {
        val keys = samples.keys.sorted()
        val n = keys.size
        if (n < 2) {
            return ArrayList()
        }
        val segments = Math.max(1, Math.min(segmentCount, n - 1))
        val xs = DoubleArray(n) { axisValue(keys[it].toDouble(), logFill) }
        val ys = DoubleArray(n) { samples[keys[it]]!!.toDouble() }

        // cost[i][j]:用第 i 个点和第 j 个点的连线,拟合 i 到 j 之间所有样本点的平方误差
        val cost = Array(n) { DoubleArray(n) }
        for (i in 0 until n) {
            for (j in i + 1 until n) {
                var sum = 0.0
                val dx = xs[j] - xs[i]
                for (k in i..j) {
                    val predicted = ys[i] + (ys[j] - ys[i]) * (xs[k] - xs[i]) / dx
                    val diff = predicted - ys[k]
                    sum += diff * diff
                }
                cost[i][j] = sum
            }
        }

        // best[s][j]:用 s 段从第 0 个点走到第 j 个点的最小误差
        val inf = Double.MAX_VALUE
        val best = Array(segments + 1) { DoubleArray(n) { inf } }
        val from = Array(segments + 1) { IntArray(n) { -1 } }
        best[0][0] = 0.0
        for (s in 1..segments) {
            for (j in s until n) {
                for (i in s - 1 until j) {
                    if (best[s - 1][i] == inf) {
                        continue
                    }
                    val value = best[s - 1][i] + cost[i][j]
                    if (value < best[s][j]) {
                        best[s][j] = value
                        from[s][j] = i
                    }
                }
            }
        }

        // 回溯出每一段的起点
        val indexes = ArrayList<Int>()
        var j = n - 1
        var s = segments
        while (true) {
            indexes.add(j)
            if (s == 0) {
                break
            }
            j = from[s][j]
            s--
        }
        indexes.reverse()

        val result = ArrayList<Point>()
        for (index in indexes) {
            result.add(Point(keys[index], samples[keys[index]]!!))
        }
        return result
    }

    /**
     * 一段的斜率(用在拐点窗口里):每十倍光照亮度变化多少,以及平均每 lux 变化多少
     */
    fun slopeText(a: Point, b: Point): String {
        val change = (b.brightness - a.brightness) / 10.0
        val decades = Math.log10((1.0 + b.lux) / (1.0 + a.lux))
        val perDecade = if (decades > 0) change / decades else 0.0
        val perLux = if (b.lux > a.lux) change / (b.lux - a.lux) else 0.0
        return "斜率:每十倍光照 " + String.format("%+.1f", perDecade) + "% · 每 lux " + String.format("%+.4f", perLux) + "%"
    }

    /**
     * 一段的斜率(用在图表上,简短)
     */
    fun slopeShortText(a: Point, b: Point): String {
        val change = (b.brightness - a.brightness) / 10.0
        val decades = Math.log10((1.0 + b.lux) / (1.0 + a.lux))
        val perDecade = if (decades > 0) change / decades else 0.0
        return "每十倍 " + String.format("%+.1f", perDecade) + "%"
    }
}
