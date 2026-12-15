#!/usr/bin/env python3
"""
夜间模式:在主页上增加"按时间段自动开关夜间模式"和"夜间模式强度",并取代之前放在样本界面的版本。

新的做法(放在主页夜间模式开关的下面,同一张卡片里):
  1. 夜间模式强度:滑块 0 ~ 200,默认 100 = 和原来一样;数值越大,夜间模式压暗得越多。
  2. 按时间段自动开关夜间模式:独立的开关 + "开始 / 结束"两个时间按钮(24 小时制,可以跨午夜)。
       - 到开始时间自动打开夜间模式,到结束时间自动关闭,主页上的夜间模式开关会同步变化;
       - 只在"到点"那一刻切换,时间段内你手动开关的结果会保留到下一个时间点;
       - 判断放在服务里已有的每 2 秒一次的定时器里(不新增定时器,不额外唤醒),
         主页打开时也会随每秒刷新同步开关状态。
  3. 夜间模式本身的算法(傍晚逐渐变暗、凌晨最暗、清晨恢复)不变,只是整体乘以"强度"。

如果你已经运行过上一个版本的 apply_night_schedule.py(时间段放在样本界面):
本脚本会把它放在样本界面里的那张卡片、代码和对 DynamicOptimize.kt 的改动一并换成新方案。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_night_schedule_v2.py            # 直接修改
    python3 apply_night_schedule_v2.py --dry-run  # 只检查,不修改

会修改/新增这些文件(全部匹配成功才会写入,任何一处找不到就一个文件都不改):
  1. app/src/main/java/com/omarea/filter/NightScheduleConfig.kt        新增/更新
  2. app/src/main/java/com/omarea/filter/DynamicOptimize.kt            夜间模式乘以"强度"
  3. app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt   定时器里按时间段切换
  4. app/src/main/java/com/omarea/filter/MainActivity.kt               主页的控件和界面同步
  5. app/src/main/res/layout/content_main.xml                          主页的新控件
  6. app/src/main/res/values/strings.xml                               字符串
  7. app/src/main/res/layout/activity_sample_edit.xml                  (如有)删除旧版放在样本界面的卡片
  8. app/src/main/java/com/omarea/filter/SampleEditActivity.kt         (如有)删除旧版的代码

可重复运行。想撤销:git checkout -- . && git clean -fd app
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv

BASE = ROOT / "app/src/main"
F_CONFIG = BASE / "java/com/omarea/filter/NightScheduleConfig.kt"
F_DYN = BASE / "java/com/omarea/filter/DynamicOptimize.kt"
F_SERVICE = BASE / "java/com/omarea/filter/service/FilterAccessibilityService.kt"
F_MAIN = BASE / "java/com/omarea/filter/MainActivity.kt"
F_MAIN_LAYOUT = BASE / "res/layout/content_main.xml"
F_STRINGS = BASE / "res/values/strings.xml"
F_SAMPLE_LAYOUT = BASE / "res/layout/activity_sample_edit.xml"
F_SAMPLE_ACT = BASE / "java/com/omarea/filter/SampleEditActivity.kt"


class PatchError(Exception):
    pass


def read(path: Path):
    """读文件,统一成 \n 处理,并记住原来是不是 CRLF,写回时还原。"""
    if not path.exists():
        raise PatchError(f"找不到文件:{path.relative_to(ROOT)}")
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" in raw)


def unique_index(text: str, anchor: str, label: str) -> int:
    n = text.count(anchor)
    if n != 1:
        raise PatchError(f"{label}:期望恰好找到 1 处锚点,实际找到 {n} 处 -> {anchor.strip()[:60]!r}")
    return text.index(anchor)


def insert_before(text: str, anchor: str, new: str, label: str) -> str:
    i = unique_index(text, anchor, label)
    return text[:i] + new + text[i:]


def insert_after(text: str, anchor: str, new: str, label: str) -> str:
    i = unique_index(text, anchor, label) + len(anchor)
    return text[:i] + new + text[i:]


def element_end(text: str, start: int, tag: str = "LinearLayout") -> int:
    """从 start(某个 <tag 的位置)开始,找到和它配对的 </tag> 结束后的位置。"""
    depth = 0
    for m in re.finditer(rf"<(/?){tag}\b[^>]*>", text[start:]):
        s = m.group(0)
        if s.startswith("</"):
            depth -= 1
            if depth == 0:
                return start + m.end()
        elif not s.endswith("/>"):
            depth += 1
    raise PatchError(f"找不到和位置 {start} 的 <{tag}> 配对的结束标签")


def line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


# ---------------------------------------------------------------- 1. NightScheduleConfig.kt
NIGHT_SCHEDULE_CONFIG_KT = r"""package com.omarea.filter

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
"""


# ---------------------------------------------------------------- 2. DynamicOptimize.kt
DYN_ORIGINAL = "                offsetPractical += brightnessOptimization()\n"
# 上一个版本(时间段放在样本界面)写进去的内容
DYN_OLD_PATCHED = r'''                offsetPractical += if (NightScheduleConfig.isEnabled(config)) {
                    // 设置了夜间模式时间段:只在这个时间段内生效(最深处的力度和原来的默认曲线一致)
                    NightScheduleConfig.getOffset(config) * 0.7
                } else {
                    brightnessOptimization()
                }
'''
DYN_NEW = "                offsetPractical += brightnessOptimization() * NightScheduleConfig.getStrength(config)\n"


def patch_dyn(text: str):
    if "NightScheduleConfig.getStrength(" in text:
        return None
    if text.count(DYN_OLD_PATCHED) == 1:
        return text.replace(DYN_OLD_PATCHED, DYN_NEW)
    if text.count(DYN_ORIGINAL) == 1:
        return text.replace(DYN_ORIGINAL, DYN_NEW)
    raise PatchError("DynamicOptimize.kt:找不到 offsetPractical += brightnessOptimization() 这一处(也不是上一版改过的样子)")


# ---------------------------------------------------------------- 3. FilterAccessibilityService.kt
SERVICE_ANCHOR = "                override fun run() {\n"
SERVICE_NEW = """                    // 夜间模式时间段:到点自动打开 / 关闭夜间模式(只读写设置,开销很小)
                    if (screenOn && NightScheduleConfig.checkSchedule(config)) {
                        handler.post { GlobalStatus.filterRefresh?.run() }
                    }
"""


def patch_service(text: str):
    if "NightScheduleConfig" in text:
        return None
    return insert_after(text, SERVICE_ANCHOR, SERVICE_NEW, "FilterAccessibilityService.kt(找不到定时器的 run())")


# ---------------------------------------------------------------- 4. MainActivity.kt
MAIN_ONCREATE_CODE = r'''        // 夜间模式强度(0~200,默认 100 = 和原来一样)
        val nightStrength = NightScheduleConfig.getStrengthPercent(config)
        night_strength.progress = nightStrength / 10
        night_strength_text.text = nightStrength.toString()
        night_strength.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                night_strength_text.text = (progress * 10).toString()
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                NightScheduleConfig.setStrengthPercent(config, (seekBar?.progress ?: 10) * 10)
                GlobalStatus.filterRefresh?.run()
            }
        })

        // 夜间模式时间段:到点自动打开 / 关闭夜间模式
        night_schedule_enabled.isChecked = NightScheduleConfig.isEnabled(config)
        night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(NightScheduleConfig.getStart(config))
        night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(NightScheduleConfig.getEnd(config))
        night_schedule_enabled.setOnClickListener {
            NightScheduleConfig.setEnabled(config, night_schedule_enabled.isChecked)
            applyNightSchedule()
        }
        night_schedule_start.setOnClickListener {
            pickNightTime(NightScheduleConfig.getStart(config)) { minutes ->
                NightScheduleConfig.setStart(config, minutes)
                night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(minutes)
                applyNightSchedule()
            }
        }
        night_schedule_end.setOnClickListener {
            pickNightTime(NightScheduleConfig.getEnd(config)) { minutes ->
                NightScheduleConfig.setEnd(config, minutes)
                night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(minutes)
                applyNightSchedule()
            }
        }

'''

MAIN_METHODS = r'''    // 弹出 24 小时制的时间选择,选好后回调"从 0 点开始的分钟数"
    private fun pickNightTime(current: Int, onPicked: (Int) -> Unit) {
        android.app.TimePickerDialog(this, android.app.TimePickerDialog.OnTimeSetListener { _, hour, minute ->
            onPicked(hour * 60 + minute)
        }, current / 60, current % 60, true).show()
    }

    // 立即按时间段判断一次;如果夜间模式的开关因此变化,同步界面并刷新滤镜
    private fun applyNightSchedule() {
        if (NightScheduleConfig.checkSchedule(config)) {
            dynamic_optimize.isChecked = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
            GlobalStatus.filterRefresh?.run()
        }
    }

'''

MAIN_UPDATE_ANCHOR = "\n            brightness_offset.progress = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) + (brightness_offset.max / 2)\n"
MAIN_UPDATE_CODE = """
            // 夜间模式的开关可能被"夜间模式时间段"自动切换:先判断一次,再把界面同步成设置里的状态
            if (NightScheduleConfig.checkSchedule(config)) {
                GlobalStatus.filterRefresh?.run()
            }
            dynamic_optimize.isChecked = config.getBoolean(SpfConfig.DYNAMIC_OPTIMIZE, SpfConfig.DYNAMIC_OPTIMIZE_DEFAULT)
"""


def patch_main(text: str):
    if "NightScheduleConfig" in text:
        return None
    text = insert_before(text, "        // 息屏关闭\n", MAIN_ONCREATE_CODE, "MainActivity.kt(找不到'息屏关闭'的位置)")
    text = insert_before(text, "    private fun restartFilter() {\n", MAIN_METHODS, "MainActivity.kt(找不到 restartFilter())")
    text = insert_after(text, MAIN_UPDATE_ANCHOR, MAIN_UPDATE_CODE, "MainActivity.kt(找不到 updateInfo() 里刷新亮度微调的那一行)")
    return text


# ---------------------------------------------------------------- 5. content_main.xml
def patch_main_layout(text: str):
    if "night_strength" in text and "night_schedule_enabled" in text:
        return None
    idx = unique_index(text, 'android:id="@+id/dynamic_optimize"', "content_main.xml(找不到夜间模式开关)")
    ll_start = text.rfind("<LinearLayout", 0, idx)
    if ll_start < 0:
        raise PatchError("content_main.xml:找不到夜间模式开关所在的 LinearLayout")
    ls = line_start(text, ll_start)
    ind = text[ls:ll_start]
    if ind.strip():
        raise PatchError("content_main.xml:LinearLayout 标签不在行首,无法安全插入")
    end = element_end(text, ll_start)
    insert_pos = text.index("\n", end) + 1

    i1, i2, i3, i4 = ind + "    ", ind + "        ", ind + "            ", ind + "                "
    block = (
        f'\n{ind}<LinearLayout\n'
        f'{i1}android:layout_width="match_parent"\n'
        f'{i1}android:layout_height="wrap_content"\n'
        f'{i1}android:layout_marginTop="16dp"\n'
        f'{i1}android:orientation="vertical">\n\n'
        f'{i1}<TextView\n'
        f'{i2}style="@style/option_title"\n'
        f'{i2}android:text="@string/night_strength_title" />\n\n'
        f'{i1}<RelativeLayout\n'
        f'{i2}android:layout_width="match_parent"\n'
        f'{i2}android:layout_height="wrap_content"\n'
        f'{i2}android:layout_marginBottom="4dp"\n'
        f'{i2}android:gravity="center_vertical">\n\n'
        f'{i2}<SeekBar\n'
        f'{i3}android:id="@+id/night_strength"\n'
        f'{i3}android:layout_width="match_parent"\n'
        f'{i3}android:layout_height="wrap_content"\n'
        f'{i3}android:max="20"\n'
        f'{i3}android:progress="10" />\n\n'
        f'{i2}<TextView\n'
        f'{i3}android:id="@+id/night_strength_text"\n'
        f'{i3}android:layout_width="wrap_content"\n'
        f'{i3}android:layout_height="wrap_content"\n'
        f'{i3}android:layout_alignParentEnd="true"\n'
        f'{i3}android:layout_centerVertical="true"\n'
        f'{i3}android:text="100" />\n'
        f'{i1}</RelativeLayout>\n\n'
        f'{i1}<TextView\n'
        f'{i2}style="@style/option_desc"\n'
        f'{i2}android:layout_marginTop="4dp"\n'
        f'{i2}android:text="@string/night_strength_desc" />\n'
        f'{ind}</LinearLayout>\n\n'
        f'{ind}<LinearLayout\n'
        f'{i1}android:layout_width="match_parent"\n'
        f'{i1}android:layout_height="wrap_content"\n'
        f'{i1}android:layout_marginTop="16dp"\n'
        f'{i1}android:orientation="vertical">\n\n'
        f'{i1}<Switch\n'
        f'{i2}android:id="@+id/night_schedule_enabled"\n'
        f'{i2}style="@style/option_title"\n'
        f'{i2}android:text="@string/night_schedule_title" />\n\n'
        f'{i1}<LinearLayout\n'
        f'{i2}android:layout_width="match_parent"\n'
        f'{i2}android:layout_height="wrap_content"\n'
        f'{i2}android:orientation="horizontal">\n\n'
        f'{i2}<Button\n'
        f'{i3}android:id="@+id/night_schedule_start"\n'
        f'{i3}style="@style/SceneButton"\n'
        f'{i3}android:layout_width="wrap_content"\n'
        f'{i3}android:text="开始 23:00"\n'
        f'{i3}android:textColor="@color/colorAccent"\n'
        f'{i3}android:textSize="12dp" />\n\n'
        f'{i2}<Button\n'
        f'{i3}android:id="@+id/night_schedule_end"\n'
        f'{i3}style="@style/SceneButton"\n'
        f'{i3}android:layout_width="wrap_content"\n'
        f'{i3}android:layout_marginStart="8dp"\n'
        f'{i3}android:text="结束 06:00"\n'
        f'{i3}android:textColor="@color/colorAccent"\n'
        f'{i3}android:textSize="12dp" />\n'
        f'{i1}</LinearLayout>\n\n'
        f'{i1}<TextView\n'
        f'{i2}style="@style/option_desc"\n'
        f'{i2}android:layout_marginTop="4dp"\n'
        f'{i2}android:text="@string/night_schedule_desc" />\n'
        f'{ind}</LinearLayout>\n')
    return text[:insert_pos] + block + text[insert_pos:]


# ---------------------------------------------------------------- 6. strings.xml
NEW_STRINGS = [
    ("night_schedule_title", "按时间段自动开关夜间模式"),
    ("night_schedule_desc", "开启后,到开始时间自动打开夜间模式,到结束时间自动关闭,上面的夜间模式开关会同步变化。"
                            "只在到点的那一刻切换,时间段内你手动开关的结果会保留到下一个时间点。需要自动亮度处于开启状态。"),
    ("night_strength_title", "夜间模式强度"),
    ("night_strength_desc", "调节夜间模式压暗的幅度:默认 100 与原来一致,数值越大夜间越暗,0 表示不压暗。"),
]


def patch_strings(text: str):
    changed = False
    anchor = re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
    for name, value in NEW_STRINGS:
        pat = re.compile(r'(<string name="%s">)[^<]*(</string>)' % name)
        if pat.search(text):
            new = pat.sub(lambda m: m.group(1) + value + m.group(2), text, count=1)
            if new != text:
                text, changed = new, True
        else:
            if not anchor:
                raise PatchError("strings.xml:找不到 smaple_clear")
            a = re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
            text = text[:a.end()] + f'{a.group(1)}<string name="{name}">{value}</string>\n' + text[a.end():]
            changed = True
    return text if changed else None


# ---------------------------------------------------------------- 7. 删除上一个版本放在样本界面的内容
OLD_ACT_CODE = r'''        // 夜间模式时间段
        night_schedule_enabled.isChecked = NightScheduleConfig.isEnabled(config)
        night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(NightScheduleConfig.getStart(config))
        night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(NightScheduleConfig.getEnd(config))
        night_schedule_enabled.setOnClickListener {
            NightScheduleConfig.setEnabled(config, night_schedule_enabled.isChecked)
        }
        night_schedule_start.setOnClickListener {
            pickNightTime(NightScheduleConfig.getStart(config)) { minutes ->
                NightScheduleConfig.setStart(config, minutes)
                night_schedule_start.text = "开始 " + NightScheduleConfig.formatTime(minutes)
            }
        }
        night_schedule_end.setOnClickListener {
            pickNightTime(NightScheduleConfig.getEnd(config)) { minutes ->
                NightScheduleConfig.setEnd(config, minutes)
                night_schedule_end.text = "结束 " + NightScheduleConfig.formatTime(minutes)
            }
        }

'''
OLD_ACT_METHOD = r'''    // 弹出 24 小时制的时间选择,选好后回调"从 0 点开始的分钟数"
    private fun pickNightTime(current: Int, onPicked: (Int) -> Unit) {
        android.app.TimePickerDialog(this, android.app.TimePickerDialog.OnTimeSetListener { _, hour, minute ->
            onPicked(hour * 60 + minute)
        }, current / 60, current % 60, true).show()
    }

'''


def patch_sample_layout(text: str):
    if "night_schedule_enabled" not in text:
        return None
    idx = unique_index(text, 'android:id="@+id/night_schedule_enabled"', "activity_sample_edit.xml")
    card = text.rfind("<LinearLayout", 0, idx)
    if card < 0:
        raise PatchError("activity_sample_edit.xml:找不到旧版夜间模式时间段卡片")
    end = element_end(text, card)
    start = line_start(text, card)
    stop = text.index("\n", end) + 1
    if text[stop:stop + 1] == "\n":          # 顺带去掉卡片后面多出来的空行
        stop += 1
    return text[:start] + text[stop:]


def patch_sample_activity(text: str):
    if "NightScheduleConfig" not in text:
        return None
    if text.count(OLD_ACT_CODE) != 1 or text.count(OLD_ACT_METHOD) != 1:
        raise PatchError("SampleEditActivity.kt:上一版放在这里的夜间模式时间段代码被改动过,无法自动删除。"
                         "请把 SampleEditActivity.kt 里含 NightScheduleConfig 和 pickNightTime 的部分发给 Claude")
    return text.replace(OLD_ACT_CODE, "").replace(OLD_ACT_METHOD, "")


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1

    results, skipped = [], []
    try:
        for path, fn, label in [
            (F_DYN, patch_dyn, "DynamicOptimize.kt"),
            (F_SERVICE, patch_service, "FilterAccessibilityService.kt"),
            (F_MAIN, patch_main, "MainActivity.kt"),
            (F_MAIN_LAYOUT, patch_main_layout, "content_main.xml"),
            (F_STRINGS, patch_strings, "strings.xml"),
            (F_SAMPLE_LAYOUT, patch_sample_layout, "activity_sample_edit.xml(旧版卡片)"),
            (F_SAMPLE_ACT, patch_sample_activity, "SampleEditActivity.kt(旧版代码)"),
        ]:
            text, crlf = read(path)
            new = fn(text)
            if new is None:
                skipped.append(label)
            else:
                results.append((path, new, crlf, label))

        if F_CONFIG.exists():
            old, crlf = read(F_CONFIG)
            if old != NIGHT_SCHEDULE_CONFIG_KT:
                results.append((F_CONFIG, NIGHT_SCHEDULE_CONFIG_KT, crlf, "NightScheduleConfig.kt"))
            else:
                skipped.append("NightScheduleConfig.kt")
        else:
            results.append((F_CONFIG, NIGHT_SCHEDULE_CONFIG_KT, False, "NightScheduleConfig.kt"))
    except PatchError as e:
        print(f"\n没有修改任何文件。原因:{e}")
        print("请把这条信息(以及对应文件的内容)发给 Claude。")
        return 2

    if not results:
        print("已经改过,跳过:" + "、".join(skipped))
        print("没有需要修改的内容,全部已经是最新状态。")
        return 0

    print("将要修改:" if DRY else "已修改:")
    for path, _, _, _ in results:
        print(f"  - {path.relative_to(ROOT)}")
    if skipped:
        print("没有需要修改 / 已经改过:" + "、".join(skipped))
    if DRY:
        print("\n这是 --dry-run,没有写入任何文件。")
        return 0

    for path, new, crlf, _ in results:
        path.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    print("\n完成。接下来:")
    print("  git diff")
    print("  git add -A && git commit -m '夜间模式:主页增加时间段自动开关和强度调节' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
