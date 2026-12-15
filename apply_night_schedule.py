#!/usr/bin/env python3
"""
给"夜间模式"加上时间段:例如只在 23:00 ~ 06:00 之间触发夜间模式。

现状(来自 DynamicOptimize.kt):打开"夜间模式"开关后,当环境光照不高于设定的上限时,
会按一条写死的时间曲线调暗(傍晚 20:50 起逐渐变暗,凌晨 0~6 点最暗,7:30 前逐渐恢复)。
这里新增一个可选的时间段:
  - 开启"按时间段触发"后,夜间模式只在你设置的 [开始, 结束) 时间段内生效,可以跨午夜;
  - 进入和结束时在 30 分钟内逐渐过渡,不会突然变暗/变亮;最暗处的力度和原来的默认曲线一致;
  - 环境光照仍然要不高于"夜间模式"设置的上限;"夜间模式"总开关仍然是前提;
  - 没开启"按时间段触发"时,完全保持原来的行为。

界面:加在"当前样本数据"界面的"平均环境光时长"卡片(没有的话就在"质感纹理"开关)下面,
一个开关加"开始 / 结束"两个时间按钮(点击弹出 24 小时制的时间选择)。
设置保存在 FILTER_SPF 里,"备份所有设置"会一并备份。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_night_schedule.py            # 直接修改
    python3 apply_night_schedule.py --dry-run  # 只检查,不修改

会修改/新增这些文件(全部匹配成功才会写入,任何一处找不到就一个文件都不改):
  1. app/src/main/java/com/omarea/filter/NightScheduleConfig.kt        新增
  2. app/src/main/java/com/omarea/filter/DynamicOptimize.kt            夜间模式的判断
  3. app/src/main/res/values/strings.xml                               新增字符串
  4. app/src/main/res/layout/activity_sample_edit.xml                  新增一张设置卡片
  5. app/src/main/java/com/omarea/filter/SampleEditActivity.kt         开关和时间选择

可重复运行。想撤销:git checkout -- . && git clean -fd app
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv

F_CONFIG = ROOT / "app/src/main/java/com/omarea/filter/NightScheduleConfig.kt"
F_DYN = ROOT / "app/src/main/java/com/omarea/filter/DynamicOptimize.kt"
F_STRINGS = ROOT / "app/src/main/res/values/strings.xml"
F_LAYOUT = ROOT / "app/src/main/res/layout/activity_sample_edit.xml"
F_ACT = ROOT / "app/src/main/java/com/omarea/filter/SampleEditActivity.kt"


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


# ---------------------------------------------------------------- 1. NightScheduleConfig.kt
NIGHT_SCHEDULE_CONFIG_KT = r"""package com.omarea.filter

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
"""


# ---------------------------------------------------------------- 2. DynamicOptimize.kt
DYN_OLD = "                offsetPractical += brightnessOptimization()\n"
DYN_NEW = """                offsetPractical += if (NightScheduleConfig.isEnabled(config)) {
                    // 设置了夜间模式时间段:只在这个时间段内生效(最深处的力度和原来的默认曲线一致)
                    NightScheduleConfig.getOffset(config) * 0.7
                } else {
                    brightnessOptimization()
                }
"""


def patch_dyn(text: str):
    if "NightScheduleConfig" in text:
        return None
    unique_index(text, DYN_OLD, "DynamicOptimize.kt(找不到 brightnessOptimization() 的调用)")
    return text.replace(DYN_OLD, DYN_NEW)


# ---------------------------------------------------------------- 3. strings.xml
def patch_strings(text: str):
    if 'name="night_schedule_title"' in text:
        return None
    m = re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
    if not m:
        raise PatchError("strings.xml:找不到 smaple_clear")
    ind = m.group(1)
    add = (f'{ind}<string name="night_schedule_title">按时间段触发夜间模式</string>\n'
           f'{ind}<string name="night_schedule_desc">开启后,夜间模式只在这个时间段内生效(需要先打开设置里的夜间模式开关,'
           f'环境光照仍需不高于夜间模式设置的上限),进入和结束时会在 30 分钟内逐渐过渡。'
           f'关闭时使用原来的默认规则:傍晚 20:50 起逐渐调暗,清晨 7:30 前逐渐恢复。</string>\n')
    return text[:m.end()] + add + text[m.end():]


# ---------------------------------------------------------------- 4. layout
def patch_layout(text: str):
    if "night_schedule_enabled" in text:
        return None
    key = 'android:id="@+id/btn_sample_import"'
    if key not in text:
        key = 'android:id="@+id/smaple_clear"'
    idx = unique_index(text, key, "layout")
    b_start = text.rfind("<Button", 0, idx)
    ll_start = text.rfind("<LinearLayout", 0, b_start)
    if b_start < 0 or ll_start < 0:
        raise PatchError("layout:没能识别出按钮所在的行")
    row_line_start = text.rfind("\n", 0, ll_start) + 1
    ind = text[row_line_start:ll_start]
    if ind.strip():
        raise PatchError("layout:LinearLayout 标签不在行首,无法安全插入")
    i1, i2, i3 = ind + "    ", ind + "        ", ind + "            "

    card = (f'{ind}<LinearLayout\n'
            f'{i1}android:layout_width="match_parent"\n'
            f'{i1}android:layout_height="wrap_content"\n'
            f'{i1}android:layout_marginLeft="16dp"\n'
            f'{i1}android:layout_marginRight="16dp"\n'
            f'{i1}android:layout_marginTop="4dp"\n'
            f'{i1}android:background="@drawable/card_bg"\n'
            f'{i1}android:orientation="vertical"\n'
            f'{i1}android:padding="10dp">\n\n'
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
            f'{i2}android:text="@string/night_schedule_desc" />\n'
            f'{ind}</LinearLayout>\n\n')
    return text[:row_line_start] + card + text[row_line_start:]


# ---------------------------------------------------------------- 5. SampleEditActivity.kt
ACT_CODE = r'''        // 夜间模式时间段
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

ACT_METHOD = r'''    // 弹出 24 小时制的时间选择,选好后回调"从 0 点开始的分钟数"
    private fun pickNightTime(current: Int, onPicked: (Int) -> Unit) {
        android.app.TimePickerDialog(this, android.app.TimePickerDialog.OnTimeSetListener { _, hour, minute ->
            onPicked(hour * 60 + minute)
        }, current / 60, current % 60, true).show()
    }

'''


def patch_activity(text: str):
    if "NightScheduleConfig" in text:
        return None
    text = insert_before(text, "        // 屏幕最低亮度调整\n", ACT_CODE, "SampleEditActivity(找不到'屏幕最低亮度调整')")
    text = insert_before(text, "    private fun restartFilter() {\n", ACT_METHOD, "SampleEditActivity(找不到 restartFilter())")
    return text


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1

    results, skipped = [], []
    try:
        for path, fn, label in [
            (F_DYN, patch_dyn, "DynamicOptimize.kt"),
            (F_STRINGS, patch_strings, "strings.xml"),
            (F_LAYOUT, patch_layout, "activity_sample_edit.xml"),
            (F_ACT, patch_activity, "SampleEditActivity.kt"),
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
        print("已经改过,跳过:" + "、".join(skipped))
    if DRY:
        print("\n这是 --dry-run,没有写入任何文件。")
        return 0

    for path, new, crlf, _ in results:
        path.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    print("\n完成。接下来:")
    print("  git diff")
    print("  git add -A && git commit -m '夜间模式增加时间段设置' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
