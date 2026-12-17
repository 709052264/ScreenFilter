#!/usr/bin/env python3
"""
修复:夜间模式设置的结束时间比实际提前(例如设 8:00 结束,7:30 效果就没了),开始时间也对不上。

原因:时间段只负责"到点打开 / 关闭夜间模式的开关",夜间模式的压暗效果本身仍然按 DynamicOptimize.kt 里
写死的内置时间曲线变化:从 20:50 开始逐渐加深,6:00 起逐渐恢复,7:30 就变成 0。
所以开关虽然在 8:00 才关,但效果 7:30 就没了(6:00 之后其实已经在逐渐变浅);开始时间也一样,
效果不是从你设置的开始时间起固定生效,而是沿着内置曲线逐渐变化。

修复:开启"按时间段自动开关夜间模式"之后,夜间模式的效果不再按内置曲线随时间变化,
而是在整个时间段内保持固定力度(= 内置曲线最深处的力度 0.63,再乘以"夜间模式强度")。
开始和结束时间因此和你设置的完全一致;强度 100 就是凌晨最深处的力度,觉得太暗就把强度调低。
没有开启时间段时,行为和以前完全一样。

前提:已经运行过 apply_night_schedule_v2.py(以及 apply_night_strength_status.py,如果运行过的话,界面状态文字也会同步更新)。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_night_fix.py            # 直接修改
    python3 apply_night_fix.py --dry-run  # 只检查,不修改

会修改:NightScheduleConfig.kt、DynamicOptimize.kt、MainActivity.kt(状态文字)、strings.xml(说明文字)。可重复运行。
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv
BASE = ROOT / "app/src/main"
F_CONFIG = BASE / "java/com/omarea/filter/NightScheduleConfig.kt"
F_DYN = BASE / "java/com/omarea/filter/DynamicOptimize.kt"
F_MAIN = BASE / "java/com/omarea/filter/MainActivity.kt"
F_STRINGS = BASE / "res/values/strings.xml"


class PatchError(Exception):
    pass


def read(path: Path):
    if not path.exists():
        raise PatchError(f"找不到文件:{path.relative_to(ROOT)}")
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" in raw)


def unique_index(text: str, anchor: str, label: str) -> int:
    n = text.count(anchor)
    if n != 1:
        raise PatchError(f"{label}:期望恰好找到 1 处锚点,实际找到 {n} 处 -> {anchor.strip()[:60]!r}")
    return text.index(anchor)


# ---------------------------------------------------------------- NightScheduleConfig.kt
CFG_ANCHOR = "    const val MAX_STRENGTH = 200\n"
CFG_NEW = """
    // 开启了时间段之后,夜间模式的压暗幅度固定为这个值(和内置夜间曲线最深处一致:0.9 × 0.7)
    const val FIXED_OFFSET = 0.63
"""


def patch_config(text: str):
    if "FIXED_OFFSET" in text:
        return None
    i = unique_index(text, CFG_ANCHOR, "NightScheduleConfig.kt(找不到 MAX_STRENGTH,请先运行 apply_night_schedule_v2.py)") + len(CFG_ANCHOR)
    return text[:i] + CFG_NEW + text[i:]


# ---------------------------------------------------------------- DynamicOptimize.kt
DYN_OLD = "                offsetPractical += brightnessOptimization() * NightScheduleConfig.getStrength(config)\n"
DYN_NEW = """                offsetPractical += if (NightScheduleConfig.isEnabled(config)) {
                    // 开启了时间段:夜间模式的开关就代表"在时间段内",效果在整个时间段内固定,不再按内置的时间曲线变化
                    -NightScheduleConfig.FIXED_OFFSET * NightScheduleConfig.getStrength(config)
                } else {
                    brightnessOptimization() * NightScheduleConfig.getStrength(config)
                }
"""
# 上一个补丁(apply_night_strength_status.py)加进来的只读方法
CURVE_OLD = r'''    /**
     * 夜间曲线在当前时间的压暗幅度(没有压暗时为 0,最深约 0.63),只用于界面显示状态
     */
    fun getNightCurveStrength(): Double {
        return -brightnessOptimization()
    }

'''
CURVE_NEW = """    /**
     * 夜间模式现在的压暗幅度(没有压暗时为 0):开启了时间段时是固定力度,否则按内置夜间曲线(最深约 0.63)。
     * 只用于界面显示状态。
     */
    fun getNightCurveStrength(config: SharedPreferences): Double {
        return if (NightScheduleConfig.isEnabled(config)) {
            NightScheduleConfig.FIXED_OFFSET
        } else {
            -brightnessOptimization()
        }
    }

"""


def patch_dyn(text: str):
    if "NightScheduleConfig.FIXED_OFFSET" in text:
        return None
    unique_index(text, DYN_OLD, "DynamicOptimize.kt(找不到夜间强度那一行,请先运行 apply_night_schedule_v2.py)")
    text = text.replace(DYN_OLD, DYN_NEW)
    if "getNightCurveStrength" in text:
        if text.count(CURVE_OLD) != 1:
            raise PatchError("DynamicOptimize.kt:getNightCurveStrength() 被改动过,无法自动更新")
        text = text.replace(CURVE_OLD, CURVE_NEW)
    return text


# ---------------------------------------------------------------- MainActivity.kt(状态文字)
TAIL_OLD = r'''        val curve = DynamicOptimize().getNightCurveStrength()
        if (curve <= 0.0) {
            return "现在:当前时间不在夜间曲线内(约 20:50 到次日 7:30),强度暂时不起作用"
        }
        val strength = NightScheduleConfig.getStrength(config)
        return "现在:夜间曲线压暗约 " + Math.round(curve * 100) + "%,乘以强度后约 " + Math.round(curve * strength * 100) + "%"
'''
TAIL_NEW = """        val strength = NightScheduleConfig.getStrength(config)
        if (NightScheduleConfig.isEnabled(config)) {
            // 开启了时间段:整个时间段内固定力度,不再按内置的时间曲线变化
            return "现在:按时间段固定压暗约 " + Math.round(NightScheduleConfig.FIXED_OFFSET * 100) + "%,乘以强度后约 " + Math.round(NightScheduleConfig.FIXED_OFFSET * strength * 100) + "%"
        }
        val curve = DynamicOptimize().getNightCurveStrength(config)
        if (curve <= 0.0) {
            return "现在:当前时间不在夜间曲线内(约 20:50 到次日 7:30),强度暂时不起作用"
        }
        return "现在:夜间曲线压暗约 " + Math.round(curve * 100) + "%,乘以强度后约 " + Math.round(curve * strength * 100) + "%"
"""


def patch_main(text: str):
    if "getNightStrengthStatus" not in text:
        return None                      # 没装过状态文字补丁,不需要改
    if "FIXED_OFFSET" in text:
        return None
    if text.count(TAIL_OLD) != 1:
        raise PatchError("MainActivity.kt:getNightStrengthStatus() 被改动过,无法自动更新")
    return text.replace(TAIL_OLD, TAIL_NEW)


# ---------------------------------------------------------------- strings.xml
NEW_STRINGS = [
    ("night_schedule_desc",
     "开启后,到开始时间自动打开夜间模式,到结束时间自动关闭,上面的夜间模式开关会同步变化。"
     "开启时间段后,夜间模式在整个时间段内保持固定的压暗力度(相当于内置夜间曲线最深处,再乘以强度),"
     "不再按内置的时间曲线逐渐变化,所以开始和结束时间就是你设置的时间。"
     "只在到点的那一刻切换,时间段内你手动开关的结果会保留到下一个时间点。需要自动亮度处于开启状态。"),
    ("night_strength_desc",
     "调节夜间模式压暗的幅度,默认 100。没有开启时间段时,在内置夜间曲线(傍晚逐渐加深、凌晨最深、清晨恢复)的基础上乘以这个倍数;"
     "开启时间段后,固定为曲线最深处的力度再乘以这个倍数。数值越大夜间越暗,0 表示不压暗。"),
]


def patch_strings(text: str):
    changed = False
    for name, value in NEW_STRINGS:
        pat = re.compile(r'(<string name="%s">)[^<]*(</string>)' % name)
        if not pat.search(text):
            raise PatchError(f"strings.xml:找不到 {name},请先运行 apply_night_schedule_v2.py")
        new = pat.sub(lambda m: m.group(1) + value + m.group(2), text, count=1)
        if new != text:
            text, changed = new, True
    return text if changed else None


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1
    results, skipped = [], []
    try:
        for path, fn, label in [(F_CONFIG, patch_config, "NightScheduleConfig.kt"),
                                (F_DYN, patch_dyn, "DynamicOptimize.kt"),
                                (F_MAIN, patch_main, "MainActivity.kt"),
                                (F_STRINGS, patch_strings, "strings.xml")]:
            text, crlf = read(path)
            new = fn(text)
            if new is None:
                skipped.append(label)
            else:
                results.append((path, new, crlf, label))
    except PatchError as e:
        print(f"\n没有修改任何文件。原因:{e}")
        return 2
    if not results:
        print("已经改过,没有需要修改的内容。")
        return 0
    print("将要修改:" if DRY else "已修改:")
    for path, _, _, _ in results:
        print(f"  - {path.relative_to(ROOT)}")
    if DRY:
        print("\n这是 --dry-run,没有写入任何文件。")
        return 0
    for path, new, crlf, _ in results:
        path.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    print("\n完成。接下来:\n  git diff\n  git add -A && git commit -m '夜间模式:开启时间段后效果固定在整个时间段内' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
