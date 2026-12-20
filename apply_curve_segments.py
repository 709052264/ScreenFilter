#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
曲线分段:用几个"拐点"(光照, 亮度)描述样本曲线,两个拐点之间是一段,段内的样本点按斜率自动均匀生成。

样本数据页(滑到最下面按钮区)新增"曲线分段"按钮,打开后:
  - 每个拐点一行:光照(lux)、亮度(%),都可以直接输入;每一段的斜率实时显示在行下面
    (每十倍光照亮度变化多少,以及平均每 lux 变化多少)。
  - "从当前样本自动估算":填入分段数(1~8),按当前样本点算出最合适的拐点,再自己微调。
  - "添加拐点" / 每行右边的 ✕ 删除拐点。
  - "每段按对数均匀生成":光照每升高相同的倍数,亮度增加相同的幅度(关闭则按直线,光照每增加相同的数值,亮度增加相同的幅度)。
  - "图表横轴用对数":低光照部分不再挤在一起。切换后图表立即变化。
  - "应用":拐点本身保持你输入的精确值,第一个拐点到最后一个拐点之间的全部样本会被替换成按斜率均匀生成的样本;
    范围之外的样本保留(和新样本冲突的会被移除,因为样本要求亮度随光照严格递增)。
图表上:拐点用橙色大点标出并写出光照和亮度,每一段中间写着这一段的斜率。
(拐点和设置保存在设置里,会包含在"备份所有设置"中;样本点改动后,对不上的拐点不再显示。)

这个功能和"最低硬件亮度"无关:拐点用的是和样本一样的亮度百分比。

用法(在仓库根目录运行,也可以把仓库路径作为参数):
    python3 apply_curve_segments.py

会新增 3 个文件、修改 4 个文件:
    新增  app/src/main/java/com/omarea/filter/CurveSegments.kt       拐点的保存、校验、生成、估算
    新增  app/src/main/res/layout/curve_segment_edit.xml              曲线分段窗口
    新增  app/src/main/res/layout/curve_segment_row.xml               窗口里的一行拐点
    修改  app/src/main/res/layout/activity_sample_edit.xml            新增"曲线分段"按钮
    修改  app/src/main/java/com/omarea/filter/SampleEditActivity.kt  窗口逻辑
    修改  app/src/main/java/com/omarea/filter/SampleDataView.kt      图表:拐点标记、对数横轴
    修改  app/src/main/java/com/omarea/filter/SampleData.kt          新增 replaceRange
"""
import os
import sys

CURVE_KT = r'''package com.omarea.filter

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
'''

EDIT_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    style="@style/dialogRoot"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:orientation="vertical">

    <TextView
        style="@style/dialogTitle"
        android:text="曲线分段" />

    <TextView
        style="@style/dialogDesc"
        android:layout_marginTop="12dp"
        android:text="用几个拐点描述曲线:两个拐点之间是一段,段内的样本点按斜率自动均匀生成。应用后,会替换第一个拐点到最后一个拐点之间的全部样本。" />

    <ScrollView
        android:layout_width="match_parent"
        android:layout_height="0dp"
        android:layout_marginHorizontal="16dp"
        android:layout_marginTop="8dp"
        android:layout_weight="1">

        <LinearLayout
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:orientation="vertical">

            <LinearLayout
                android:id="@+id/segment_rows"
                android:layout_width="match_parent"
                android:layout_height="wrap_content"
                android:orientation="vertical" />

            <Button
                android:id="@+id/segment_add_row"
                style="@style/SceneButton"
                android:layout_width="wrap_content"
                android:layout_marginTop="10dp"
                android:text="添加拐点"
                android:textColor="@color/colorAccent"
                android:textSize="12dp" />

            <LinearLayout
                android:layout_width="match_parent"
                android:layout_height="wrap_content"
                android:layout_marginTop="10dp"
                android:gravity="center_vertical"
                android:orientation="horizontal">

                <TextView
                    android:layout_width="wrap_content"
                    android:layout_height="wrap_content"
                    android:text="分段数" />

                <EditText
                    android:id="@+id/segment_count"
                    android:layout_width="48dp"
                    android:layout_height="wrap_content"
                    android:layout_marginStart="8dp"
                    android:gravity="center"
                    android:imeOptions="actionDone"
                    android:inputType="number"
                    android:maxLength="1"
                    android:maxLines="1"
                    android:minHeight="0dp"
                    android:paddingTop="8dp"
                    android:paddingBottom="8dp"
                    android:selectAllOnFocus="true"
                    android:textSize="14sp" />

                <Button
                    android:id="@+id/segment_estimate"
                    style="@style/SceneButton"
                    android:layout_width="wrap_content"
                    android:layout_marginStart="8dp"
                    android:text="从当前样本自动估算"
                    android:textColor="@color/colorAccent"
                    android:textSize="12dp" />
            </LinearLayout>

            <CheckBox
                android:id="@+id/segment_fill_log"
                android:layout_width="wrap_content"
                android:layout_height="wrap_content"
                android:layout_marginTop="10dp"
                android:text="每段按对数均匀生成(关闭则按直线均匀)" />

            <CheckBox
                android:id="@+id/segment_axis_log"
                android:layout_width="wrap_content"
                android:layout_height="wrap_content"
                android:text="图表横轴用对数(方便看低光照部分)" />
        </LinearLayout>
    </ScrollView>

    <LinearLayout
        android:layout_width="match_parent"
        android:layout_height="wrap_content"
        android:layout_marginHorizontal="16dp"
        android:layout_marginTop="20dp"
        android:orientation="horizontal">

        <Button
            android:id="@+id/segment_cancel"
            style="@style/dialogCancelBtn"
            android:text="@string/sample_edit_cancel" />

        <Button
            android:id="@+id/segment_apply"
            style="@style/dialogConfirmBtn"
            android:text="应用" />
    </LinearLayout>
</LinearLayout>
'''

ROW_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:layout_width="match_parent"
    android:layout_height="wrap_content"
    android:layout_marginTop="8dp"
    android:orientation="vertical">

    <LinearLayout
        android:layout_width="match_parent"
        android:layout_height="wrap_content"
        android:gravity="center_vertical"
        android:orientation="horizontal">

        <EditText
            android:id="@+id/segment_lux"
            android:layout_width="0dp"
            android:layout_height="wrap_content"
            android:layout_weight="1"
            android:hint="光照(lux)"
            android:imeOptions="actionNext"
            android:inputType="number"
            android:maxLength="6"
            android:maxLines="1"
            android:minHeight="0dp"
            android:paddingTop="8dp"
            android:paddingBottom="8dp"
            android:selectAllOnFocus="true"
            android:textSize="14sp" />

        <EditText
            android:id="@+id/segment_brightness"
            android:layout_width="0dp"
            android:layout_height="wrap_content"
            android:layout_marginStart="16dp"
            android:layout_weight="1"
            android:hint="亮度(%)"
            android:imeOptions="actionDone"
            android:inputType="numberDecimal"
            android:maxLength="5"
            android:maxLines="1"
            android:minHeight="0dp"
            android:paddingTop="8dp"
            android:paddingBottom="8dp"
            android:selectAllOnFocus="true"
            android:textSize="14sp" />

        <TextView
            android:id="@+id/segment_remove"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:clickable="true"
            android:padding="10dp"
            android:text="✕"
            android:textSize="16sp" />
    </LinearLayout>

    <TextView
        android:id="@+id/segment_slope"
        style="@style/option_desc"
        android:text="" />
</LinearLayout>
'''

ONDRAW = r'''    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)

        val potintRadius = 6f
        val paint = Paint()
        paint.strokeWidth = 2f

        val samples = GlobalStatus.sampleData!!.getAllSamples()
        val xPoints = samples.keys.sorted()

        val config = context.getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)
        // 横轴是否用对数(在"曲线分段"窗口里切换)
        val logAxis = CurveSegments.isLogAxis(config)
        val maxLux = 40000.0

        val innerPadding = 60f

        val chartWidth = this.width - innerPadding - innerPadding
        val ratioY = ((this.height - innerPadding - innerPadding) * 1.0 / 1000).toFloat() // 纵向比率
        val stratY = height - innerPadding
        val axisMax = CurveSegments.axisValue(maxLux, logAxis)

        // 光照 -> 横坐标
        fun xOf(lux: Double): Float {
            return (CurveSegments.axisValue(lux, logAxis) / axisMax * chartWidth).toFloat() + innerPadding
        }

        val pathFilterAlpha = Path()
        var isFirstPoint = true

        paint.textSize = 20f
        if (!logAxis) {
            for (point in 1..400) {
                val x = xOf(point * 100.0)
                if (point % 10 == 0) {
                    paint.color = Color.parseColor("#000000")
                    canvas.drawText((point * 100).toString() + "(lux)", x - 40f, this.height - innerPadding + 35, paint)
                    canvas.drawCircle(x, this.height - innerPadding, potintRadius, paint)
                } else {
                    paint.color = Color.parseColor("#dddddd")
                    canvas.drawCircle(x, this.height - innerPadding, potintRadius, paint)
                }
                if (point % 5 == 0) {
                    paint.color = Color.parseColor("#dddddd")
                    canvas.drawLine(x, innerPadding, x, this.height - innerPadding, paint)
                }
            }
        } else {
            // 对数横轴:1、10、100、1000、10000 lux 和它们的整数倍
            val bases = doubleArrayOf(1.0, 10.0, 100.0, 1000.0, 10000.0)
            for (base in bases) {
                for (multiple in 1..9) {
                    val lux = base * multiple
                    if (lux > maxLux) {
                        continue
                    }
                    val x = xOf(lux)
                    paint.color = Color.parseColor("#dddddd")
                    canvas.drawLine(x, innerPadding, x, this.height - innerPadding, paint)
                    if (multiple == 1 || multiple == 2 || multiple == 5) {
                        paint.color = Color.parseColor("#000000")
                        canvas.drawText(lux.toInt().toString() + "(lux)", x - 40f, this.height - innerPadding + 35, paint)
                    }
                    canvas.drawCircle(x, this.height - innerPadding, potintRadius, paint)
                }
            }
        }

        for (point in 0..10) {
            paint.color = Color.parseColor("#000000")
            canvas.drawText((point * 10).toString() + "%", 10f, innerPadding + ((1000 - point * 100) * ratioY).toInt() + 8, paint)
            canvas.drawCircle(innerPadding, innerPadding + ((1000 - point * 100) * ratioY).toInt(), 3f, paint)
            if (point > 0) {
                paint.color = Color.parseColor("#dddddd")
                canvas.drawLine(innerPadding, innerPadding + ((1000 - point * 100) * ratioY).toInt(), (this.width - innerPadding), innerPadding + ((1000 - point * 100) * ratioY).toInt(), paint)
            }
        }

        paint.color = Color.parseColor("#000000")
        for (point in xPoints) {
            val pointX = xOf(point.toDouble())
            val sample = samples.get(point)!!

            if (isFirstPoint) {
                pathFilterAlpha.moveTo(pointX, stratY - (sample * ratioY))
                isFirstPoint = false
                canvas.drawLine(innerPadding, innerPadding / 2, innerPadding, this.height - innerPadding, paint)
                canvas.drawLine(innerPadding, this.height - innerPadding, this.width - innerPadding / 2, this.height - innerPadding, paint)
            } else {
                pathFilterAlpha.lineTo(pointX, stratY - (sample * ratioY))

                paint.color = Color.parseColor("#8BC34A")
                canvas.drawCircle(pointX, stratY - (sample * ratioY), potintRadius, paint)
            }
        }

        paint.reset()
        paint.isAntiAlias = true
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = 4f

        paint.color = Color.parseColor("#8BC34A")
        canvas.drawPath(pathFilterAlpha, paint)

        // 曲线分段的拐点:橙色大点 + 光照/亮度,以及每一段的斜率(只显示样本里还在的拐点)
        val segmentPoints = CurveSegments.load(config).filter { samples[it.lux] == it.brightness }
        if (segmentPoints.isNotEmpty()) {
            paint.reset()
            paint.isAntiAlias = true
            paint.textSize = 22f
            for (i in segmentPoints.indices) {
                val p = segmentPoints[i]
                val px = xOf(p.lux.toDouble())
                val py = stratY - (p.brightness * ratioY)
                if (i > 0) {
                    val prev = segmentPoints[i - 1]
                    val middleX = (xOf(prev.lux.toDouble()) + px) / 2
                    val middleY = (stratY - (prev.brightness * ratioY) + py) / 2
                    paint.color = Color.parseColor("#757575")
                    canvas.drawText(CurveSegments.slopeShortText(prev, p), middleX - 40f, middleY + 34f, paint)
                }
                paint.color = Color.parseColor("#FF9800")
                canvas.drawCircle(px, py, 11f, paint)
                paint.color = Color.parseColor("#000000")
                canvas.drawText(p.lux.toString() + "lux " + (p.brightness / 10.0).toString() + "%", px + 14f, py - 14f, paint)
            }
        }
    }
}
'''

DIALOG = r'''    /**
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
        countView.setText("3")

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

        // 打开时:有保存过的拐点就用它,没有就从当前样本估算 3 段
        val saved = CurveSegments.load(config)
        val initial = if (saved.size >= 2) saved else CurveSegments.estimate(GlobalStatus.sampleData!!.getAllSamples(), 3, fillLogView.isChecked)
        if (initial.size >= 2) {
            fillRows(initial)
        } else {
            addRow("", "")
            addRow("", "")
        }

        dialogView.findViewById<View>(R.id.segment_add_row).setOnClickListener {
            addRow("", "")
        }
        dialogView.findViewById<View>(R.id.segment_estimate).setOnClickListener {
            val count = (countView.text.toString().trim().toIntOrNull() ?: 3).coerceIn(1, 8)
            val points = CurveSegments.estimate(GlobalStatus.sampleData!!.getAllSamples(), count, fillLogView.isChecked)
            if (points.size < 2) {
                Toast.makeText(this, "样本太少,没法估算", Toast.LENGTH_SHORT).show()
            } else {
                countView.setText(count.toString())
                fillRows(points)
            }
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

'''

BUTTON_ANCHOR = '''                    android:text="@string/smaple_clear"
                    android:textSize="12dp" />
'''
BUTTON_NEW = '''
                <Button
                    android:textColor="@color/colorAccent"
                    android:id="@+id/btn_curve_segments"
                    android:layout_marginStart="8dp"
                    android:layout_marginTop="10dp"
                    style="@style/SceneButton"
                    android:layout_width="wrap_content"
                    android:text="曲线分段"
                    android:textSize="12dp" />
'''

SAMPLE_DATA_ANCHOR = '''    fun replaceSample(lux: Int, sample: Int) {
        removeSample(lux)
        addSample(lux, sample)
    }
'''
SAMPLE_DATA_NEW = '''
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
'''

WIRE_ANCHOR = '        // 导入 / 导出样本数据\n'
WIRE_NEW = '''        // 曲线分段
        btn_curve_segments.setOnClickListener { openCurveSegments() }

'''
RESTART_ANCHOR = '    private fun restartFilter() {\n'

ONDRAW_START = '    override fun onDraw(canvas: Canvas) {\n'
ONDRAW_CHECK = 'val ratioX = (this.width - innerPadding - innerPadding) * 1.0 / 40000'


def find_file(root, name, must_contain):
    hits = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('.git', 'build', 'node_modules', '.gradle')]
        if name in files:
            path = os.path.join(base, name)
            if must_contain in path.replace(os.sep, '/'):
                hits.append(path)
    if len(hits) != 1:
        sys.exit('找不到唯一的 %s(找到 %d 个,路径需包含 %s)。请在仓库根目录运行,或把仓库路径作为参数。' % (name, len(hits), must_contain))
    return hits[0]


def read(path):
    with open(path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    crlf = '\r\n' in text
    return text.replace('\r\n', '\n'), crlf


def write(path, text, crlf=False):
    if crlf:
        text = text.replace('\n', '\r\n')
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def replace_once(text, old, new, what):
    n = text.count(old)
    if n != 1:
        sys.exit('%s:找到 %d 处(应为 1 处),代码和预期不一样,没有修改任何文件。' % (what, n))
    return text.replace(old, new, 1)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    java = 'app/src/main/java/com/omarea/filter/'
    layout = 'app/src/main/res/layout/'
    data_path = find_file(root, 'SampleData.kt', java)
    edit_path = find_file(root, 'SampleEditActivity.kt', java)
    view_path = find_file(root, 'SampleDataView.kt', java)
    main_xml_path = find_file(root, 'activity_sample_edit.xml', layout)
    java_dir = os.path.dirname(data_path)
    layout_dir = os.path.dirname(main_xml_path)
    new_files = [
        (os.path.join(java_dir, 'CurveSegments.kt'), CURVE_KT),
        (os.path.join(layout_dir, 'curve_segment_edit.xml'), EDIT_XML),
        (os.path.join(layout_dir, 'curve_segment_row.xml'), ROW_XML),
    ]
    if os.path.exists(new_files[0][0]):
        sys.exit('已经改过了(CurveSegments.kt 已存在),没有再次修改。')
    for path, _ in new_files[1:]:
        if os.path.exists(path):
            sys.exit('%s 已存在,没有修改。' % path)

    data, data_crlf = read(data_path)
    edit, edit_crlf = read(edit_path)
    view, view_crlf = read(view_path)
    main_xml, main_xml_crlf = read(main_xml_path)

    data = replace_once(data, SAMPLE_DATA_ANCHOR, SAMPLE_DATA_ANCHOR + SAMPLE_DATA_NEW, 'SampleData.kt: replaceSample')
    main_xml = replace_once(main_xml, BUTTON_ANCHOR, BUTTON_ANCHOR + BUTTON_NEW, 'activity_sample_edit.xml: 清空自定义按钮')
    edit = replace_once(edit, WIRE_ANCHOR, WIRE_NEW + WIRE_ANCHOR, 'SampleEditActivity.kt: 导入/导出按钮前')
    edit = replace_once(edit, RESTART_ANCHOR, DIALOG + RESTART_ANCHOR, 'SampleEditActivity.kt: restartFilter')
    if view.count(ONDRAW_START) != 1 or view.count(ONDRAW_CHECK) != 1:
        sys.exit('SampleDataView.kt:onDraw 和预期的原始版本不一样(可能被改过),没有修改任何文件。')
    view = view[:view.index(ONDRAW_START)] + ONDRAW

    for path, text in new_files:
        write(path, text)
    write(data_path, data, data_crlf)
    write(main_xml_path, main_xml, main_xml_crlf)
    write(edit_path, edit, edit_crlf)
    write(view_path, view, view_crlf)
    print('已新增:')
    for path, _ in new_files:
        print('  ' + path)
    print('已修改:')
    for p in (main_xml_path, edit_path, view_path, data_path):
        print('  ' + p)


if __name__ == '__main__':
    main()
