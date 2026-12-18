package com.omarea.filter

object GlobalStatus {
    var filterEnabled = false

    var currentLux: Float = 0F
    var avgLux: Float = 0F
    var currentFilterBrightness: Int = 0
    var currentFilterAlpah: Int = 0
    var sampleData: SampleData? = null

    // 夜间模式强度算出的精确滤镜浓度:first = 对应的目标亮度值,second = 滤镜浓度(0~1000)
    @Volatile
    var alphaOverride: Pair<Int, Int>? = null

    var filterOpen: Runnable? = null
    var filterUpdateTexture: Runnable? = null
    var filterClose: Runnable? = null
    var filterRefresh: Runnable? = null
    var filterManualUpdate: Runnable? = null
    var filterManualBrightness: Int = -1
    var screenCap: Runnable? = null
    var isLandscape = false
}
