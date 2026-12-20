package com.omarea.filter

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.View

/**
 * TODO: document your custom view class.
 */
class SampleDataView : View {
    constructor(context: Context) : super(context) {
        init(null, 0)
    }

    constructor(context: Context, attrs: AttributeSet) : super(context, attrs) {
        init(attrs, 0)
    }

    constructor(context: Context, attrs: AttributeSet, defStyle: Int) : super(context, attrs, defStyle) {
        init(attrs, defStyle)
    }

    private fun init(attrs: AttributeSet?, defStyle: Int) {
        // Load attributes
        val a = context.obtainStyledAttributes(attrs, R.styleable.MyView, defStyle, 0)
        a.recycle()
        invalidateTextPaintAndMeasurements()
    }

    private fun invalidateTextPaintAndMeasurements() {}

    override fun onDraw(canvas: Canvas) {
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
