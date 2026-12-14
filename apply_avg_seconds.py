#!/usr/bin/env python3
"""
增加一个设置:"平均环境光时长"(2~30 秒,默认 8 秒),放在"当前样本数据"界面的
"质感纹理"开关下面、"导入/导出样本数据"按钮上面。

关于默认值:原来的代码里平均窗口写死的是 8000 毫秒(注释和界面文字写的是"十秒",但实际是 8 秒),
所以默认保持 8 秒,升级后行为不变;想用 10 秒,在设置里拖到 10 即可。

调整的是:
  - 平均环境光取最近多少秒的数据;
  - 滤镜按平均值正常调整一次的间隔(定时器每 2 秒触发一次,每隔「时长÷2」次调整一次,8 秒时和原来一样)。
另外把传感器历史记录的上限从 100 条提高到 300 条,保证 30 秒的窗口也有足够的数据。
不新增任何定时器,不增加耗电。设置保存在 FILTER_SPF 里,"备份所有设置"会一并备份。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_avg_seconds.py            # 直接修改
    python3 apply_avg_seconds.py --dry-run  # 只检查,不修改

会修改/新增这些文件(全部匹配成功才会写入,任何一处找不到就一个文件都不改):
  1. app/src/main/java/com/omarea/filter/AvgLightConfig.kt             新增
  2. app/src/main/res/values/strings.xml                                新增两个字符串
  3. app/src/main/res/layout/activity_sample_edit.xml                   新增一张设置卡片
  4. app/src/main/java/com/omarea/filter/SampleEditActivity.kt         读取/保存设置
  5. app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt   使用设置

可重复运行。想撤销:git checkout -- . && git clean -fd app
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv

F_CONFIG = ROOT / "app/src/main/java/com/omarea/filter/AvgLightConfig.kt"
F_STRINGS = ROOT / "app/src/main/res/values/strings.xml"
F_LAYOUT = ROOT / "app/src/main/res/layout/activity_sample_edit.xml"
F_ACT = ROOT / "app/src/main/java/com/omarea/filter/SampleEditActivity.kt"
F_SERVICE = ROOT / "app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt"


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


# ---------------------------------------------------------------- 1. AvgLightConfig.kt
AVG_LIGHT_CONFIG_KT = r"""package com.omarea.filter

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
"""


# ---------------------------------------------------------------- 2. strings.xml
def patch_strings(text: str):
    if 'name="avg_light_seconds_title"' in text:
        return None
    m = re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
    if not m:
        raise PatchError("strings.xml:找不到 smaple_clear")
    ind = m.group(1)
    add = (f'{ind}<string name="avg_light_seconds_title">平均环境光时长</string>\n'
           f'{ind}<string name="avg_light_seconds_desc">取最近这段时间内的平均环境光来调整滤镜,'
           f'滤镜也大约每隔这么久按平均值调整一次。时间越长越平稳,但对光线变化的响应越慢'
           f'(光线突然大幅变亮时仍会较快响应)。默认 8 秒。</string>\n')
    return text[:m.end()] + add + text[m.end():]


# ---------------------------------------------------------------- 3. layout
def patch_layout(text: str):
    if "avg_light_seconds" in text:
        return None
    # 插在"导入/导出样本数据"那一行的上面(没有的话,插在"清空自定义"那一行的上面)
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
            f'{i1}android:orientation="vertical">\n\n'
            f'{i1}<TextView\n'
            f'{i2}style="@style/option_title"\n'
            f'{i2}android:text="@string/avg_light_seconds_title" />\n\n'
            f'{i1}<LinearLayout\n'
            f'{i2}android:layout_width="match_parent"\n'
            f'{i2}android:layout_height="wrap_content"\n'
            f'{i2}android:orientation="horizontal">\n\n'
            f'{i2}<SeekBar\n'
            f'{i3}android:id="@+id/avg_light_seconds"\n'
            f'{i3}android:layout_width="0dp"\n'
            f'{i3}android:layout_height="wrap_content"\n'
            f'{i3}android:layout_weight="1"\n'
            f'{i3}android:max="28"\n'
            f'{i3}android:progress="6" />\n\n'
            f'{i2}<TextView\n'
            f'{i3}android:id="@+id/avg_light_seconds_value"\n'
            f'{i3}android:layout_width="56dp"\n'
            f'{i3}android:layout_height="wrap_content"\n'
            f'{i3}android:layout_gravity="center_vertical"\n'
            f'{i3}android:gravity="end"\n'
            f'{i3}android:paddingRight="10dp"\n'
            f'{i3}android:text="8 秒" />\n'
            f'{i1}</LinearLayout>\n\n'
            f'{i1}<TextView\n'
            f'{i2}style="@style/option_desc"\n'
            f'{i2}android:layout_marginTop="10dp"\n'
            f'{i2}android:text="@string/avg_light_seconds_desc" />\n'
            f'{ind}</LinearLayout>\n\n')
    return text[:row_line_start] + card + text[row_line_start:]


# ---------------------------------------------------------------- 4. SampleEditActivity.kt
ACT_CODE = r'''        // 平均环境光时长(秒):滑块 0..28 对应 2..30 秒
        val avgLightSeconds = AvgLightConfig.getSeconds(config)
        avg_light_seconds.progress = avgLightSeconds - AvgLightConfig.MIN_SECONDS
        avg_light_seconds_value.text = "$avgLightSeconds 秒"
        avg_light_seconds.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                avg_light_seconds_value.text = "${progress + AvgLightConfig.MIN_SECONDS} 秒"
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                if (seekBar != null) {
                    AvgLightConfig.setSeconds(config, seekBar.progress + AvgLightConfig.MIN_SECONDS)
                }
            }
        })

'''


def patch_activity(text: str):
    if "AvgLightConfig" in text:
        return None
    return insert_before(text, "        // 屏幕最低亮度调整\n", ACT_CODE, "SampleEditActivity(找不到'屏幕最低亮度调整')")


# ---------------------------------------------------------------- 5. FilterAccessibilityService.kt
SERVICE_OLD = """                override fun run() {
                    if (screenOn) {
                        handler.post {
                            lastValue = smoothLightTimerTick(periodNum != 0, lastValue, if (periodNum != 0) 2000 else 8000) // 取最近10秒内的数据)
                        }
                    }
                    periodNum += 1
                    periodNum %= 4
                }
"""

SERVICE_NEW = """                override fun run() {
                    // 平均环境光的时长(秒)可以在"当前样本数据"界面设置,默认 8 秒;
                    // 定时器每 2 秒触发一次,每隔「时长÷2」次按平均值正常调整一次滤镜
                    val avgSeconds = AvgLightConfig.getSeconds(config)
                    val periodTicks = AvgLightConfig.getPeriodTicks(avgSeconds)
                    if (screenOn) {
                        handler.post {
                            lastValue = smoothLightTimerTick(periodNum != 0, lastValue, if (periodNum != 0) 2000 else avgSeconds * 1000L)
                        }
                    }
                    periodNum += 1
                    periodNum %= periodTicks
                }
"""

CAP_OLD = "        if (lightHistory.size > 100) {\n"
CAP_NEW = "        if (lightHistory.size > 300) {\n"


def patch_service(text: str):
    if "AvgLightConfig" in text:
        return None
    for anchor, name in ((SERVICE_OLD, "平滑亮度定时器的 run()"), (CAP_OLD, "传感器历史记录上限")):
        n = text.count(anchor)
        if n != 1:
            raise PatchError(f"FilterAccessibilityService.kt:期望恰好找到 1 处{name},实际找到 {n} 处")
    return text.replace(SERVICE_OLD, SERVICE_NEW).replace(CAP_OLD, CAP_NEW)


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1

    results, skipped = [], []
    try:
        for path, fn, label in [
            (F_STRINGS, patch_strings, "strings.xml"),
            (F_LAYOUT, patch_layout, "activity_sample_edit.xml"),
            (F_ACT, patch_activity, "SampleEditActivity.kt"),
            (F_SERVICE, patch_service, "FilterAccessibilityService.kt"),
        ]:
            text, crlf = read(path)
            new = fn(text)
            if new is None:
                skipped.append(label)
            else:
                results.append((path, new, crlf, label))

        if F_CONFIG.exists():
            old, crlf = read(F_CONFIG)
            if old != AVG_LIGHT_CONFIG_KT:
                results.append((F_CONFIG, AVG_LIGHT_CONFIG_KT, crlf, "AvgLightConfig.kt"))
            else:
                skipped.append("AvgLightConfig.kt")
        else:
            results.append((F_CONFIG, AVG_LIGHT_CONFIG_KT, False, "AvgLightConfig.kt"))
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
    print("  git add -A && git commit -m '增加平均环境光时长设置' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
