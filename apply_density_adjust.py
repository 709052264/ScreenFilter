#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
亮度微调、夜间模式强度:在"滤镜浓度"上均匀变化,并且支持"最低硬件亮度"小于 100% 的设置。

背景(最低硬件亮度 16%,5 lux 样本亮度约 3.7% 时):
  以前:亮度微调是直接从屏幕亮度里减去几个百分点。-2% 浓度 67.5,-4% 减到负数,被夹到最低亮度,浓度直接 97.5。
  现在:-1% -> 58.0, -2% -> 64.2, -3% -> 70.5, -4% -> 76.8, -5% -> 83.0, -6% -> 89.3(每 1% 约 +6.3 浓度),
        到最大浓度才封顶。
  夜间强度:最低硬件亮度小于 100% 时,以前走的是"亮度按比例变化"的备用算法;现在同样在浓度上线性变化。

做法:用一个统一的"暗度"刻度(单位和滤镜浓度一样):
  - 亮度低于最低硬件亮度:暗度 = 滤镜浓度(和 FilterViewConfig 的换算完全一致);
  - 亮度高于最低硬件亮度:没有滤镜,暗度从 0 往负方向延伸,斜率取浓度曲线的平均斜率。
  亮度微调和夜间强度都在这个刻度上加减,再换回亮度值,并把精确的浓度交给滤镜。
  高于最低硬件亮度时(只用硬件调光),亮度微调和以前完全一样;没有任何调整、夜间强度 100% 且无微调时,结果也和以前完全一样。
  微调越过最低硬件亮度的那一小段,会改按浓度均匀变化。

用法(在仓库根目录运行,也可以把仓库路径作为参数;需要先运行过 apply_night_strength_fix.py):
    python3 apply_density_adjust.py

会修改三个文件:
    app/src/main/java/com/omarea/filter/DynamicOptimize.kt      新算法
    app/src/main/java/com/omarea/filter/FilterViewManager.kt    硬件调光模式下也使用精确浓度
    app/src/main/java/com/omarea/filter/SampleEditActivity.kt   手动预览亮度时清除精确浓度,避免预览不准
"""
import os
import sys

# ---------------- DynamicOptimize.kt ----------------
REGION_START = '''    /**
     * 找到滤镜浓度最接近 target 的亮度值。'''
REGION_END = '''        return Pair(alphaNone / 10.0, alphaNight / 10.0)
    }
'''

NEW_REGION_1 = '''    // 夜间模式 / 亮度微调的计算结果:brightness 是要设置的亮度值;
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
'''

NIGHT_DENSITY_OFFSET_PLAIN = '''        val staticOffset = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) / 100.0
'''
NIGHT_DENSITY_OFFSET_LIMIT = '''        val staticOffset = currentStaticOffset(luxValue, config)
'''

NEW_REGION_2 = '''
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
'''

# ---------------- FilterViewManager.kt ----------------
VM_OLD = 'val alpha = if (precise != null && precise.first == brightness && filterBrightness >= FilterViewConfig.FILTER_BRIGHTNESS_MAX) {'
VM_NEW = 'val alpha = if (precise != null && precise.first == brightness) {'

# ---------------- SampleEditActivity.kt ----------------
SE_OLD = '''    private fun filterUpdate(screenBrightness: Int) {
        GlobalStatus.filterManualBrightness = screenBrightness
'''
SE_NEW = '''    private fun filterUpdate(screenBrightness: Int) {
        // 手动预览这个亮度:不要用夜间模式 / 亮度微调算出的精确浓度,按样本曲线显示
        GlobalStatus.alphaOverride = null
        GlobalStatus.filterManualBrightness = screenBrightness
'''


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


def write(path, text, crlf):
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
    dyn_path = find_file(root, 'DynamicOptimize.kt', java)
    vm_path = find_file(root, 'FilterViewManager.kt', java)
    se_path = find_file(root, 'SampleEditActivity.kt', java)

    dyn, dyn_crlf = read(dyn_path)
    vm, vm_crlf = read(vm_path)
    se, se_crlf = read(se_path)

    if 'class DarknessScale' in dyn:
        sys.exit('已经改过了(DynamicOptimize.kt 里已有 DarknessScale),没有再次修改。')
    if 'private class NightResult' not in dyn or 'GlobalStatus.alphaOverride' not in dyn:
        sys.exit('请先运行 apply_night_strength_fix.py(DynamicOptimize.kt 里没有夜间强度的新算法),没有修改。')

    # 1) DynamicOptimize.kt:替换 brightnessForAlpha / NightResult / nightBrightness / nightDensity 这一整段
    if dyn.count(REGION_START) != 1 or dyn.count(REGION_END) != 1:
        sys.exit('DynamicOptimize.kt:找不到要替换的代码段起止位置,代码和预期不一样,没有修改任何文件。')
    a = dyn.index(REGION_START)
    b = dyn.index(REGION_END) + len(REGION_END)
    if b <= a:
        sys.exit('DynamicOptimize.kt:代码段起止位置顺序不对,没有修改任何文件。')
    offset_line = NIGHT_DENSITY_OFFSET_LIMIT if 'private fun currentStaticOffset' in dyn else NIGHT_DENSITY_OFFSET_PLAIN
    dyn = dyn[:a] + NEW_REGION_1 + offset_line + NEW_REGION_2 + dyn[b:]

    # 2) FilterViewManager.kt:硬件调光模式下也使用精确浓度
    vm = replace_once(vm, VM_OLD, VM_NEW, 'FilterViewManager.kt: 精确浓度的使用条件')

    # 3) SampleEditActivity.kt:手动预览亮度时清除精确浓度
    se = replace_once(se, SE_OLD, SE_NEW, 'SampleEditActivity.kt: filterUpdate')

    write(dyn_path, dyn, dyn_crlf)
    write(vm_path, vm, vm_crlf)
    write(se_path, se, se_crlf)
    print('已修改:')
    for p in (dyn_path, vm_path, se_path):
        print('  ' + p)


if __name__ == '__main__':
    main()
