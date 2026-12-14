#!/usr/bin/env python3
"""
修复"平均环境光"卡在旧数值下不来的问题(例如环境光已经是 0,平均值却一直停在 2 左右)。

原因:FilterAccessibilityService.getTimeRangeAvgLux() 里

    val virtualSample = lightHistory.last.apply { time = currentTime }

修改的是 lightHistory 里真实的最后一条记录(不是副本),把它的时间改成了"现在"。
结果最后一次上报的数值(例如 0)永远没有权重,那段时间被算给了倒数第二次的数值(例如 2),
于是传感器不再上报之后,平均值就一直停在倒数第二次的数值上。

修复:
  1. 虚拟样本改为新建对象,不再修改真实记录;
  2. 平均值的除数,从固定的窗口长度改为"窗口内实际有数据覆盖的时长"
     (否则刚开启滤镜、历史不足一个窗口时,平均值会被压得很低)。
不新增任何定时器,不增加耗电。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_avg_fix.py            # 直接修改
    python3 apply_avg_fix.py --dry-run  # 只检查,不修改

只会修改 app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt。
可重复运行。想撤销:git checkout -- app
"""
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv
TARGET = ROOT / "app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt"

START = "    private fun getTimeRangeAvgLux(range: Long): Float {\n"
END = "    /**\n     * 更新滤镜 使用最近的光线传感器样本平均值\n     */\n"

NEW_FUNC = r'''    private fun getTimeRangeAvgLux(range: Long): Float {
        // 先复制一份,避免遍历时被改动
        val copy = ArrayList<LightHistory>(lightHistory)
        if (copy.isEmpty()) {
            return -1F
        }

        val currentTime = System.currentTimeMillis()
        val rangeStart = currentTime - range
        val lastLux = copy.last().lux

        // 虚拟一个样本,表示光线传感器最后一次上报的数值一直保持到现在,这样样本数据就成了闭合的区间。
        // 注意:必须新建对象。以前直接修改 lightHistory.last 的 time,会把真实记录的时间改成"现在",
        // 导致最后一次上报的数值(例如 0)永远没有权重,平均值一直停在倒数第二次的数值上。
        copy.add(LightHistory().apply {
            time = currentTime
            lux = lastLux
        })

        var totalLux = 0.0
        // 窗口内实际有数据覆盖的时长(刚开启滤镜时,历史不足整个窗口)
        var coveredTime = 0L
        var lastHistory: LightHistory? = null
        for (history in copy) {
            if (history.time > rangeStart && lastHistory != null) {
                val startTime = if (lastHistory.time < rangeStart) rangeStart else lastHistory.time
                val duration = history.time - startTime
                totalLux += lastHistory.lux.toDouble() * duration
                coveredTime += duration
            }
            lastHistory = history
        }

        return if (coveredTime > 0) {
            (totalLux / coveredTime).toFloat()
        } else {
            lastLux
        }
    }

'''


class PatchError(Exception):
    pass


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1
    try:
        if not TARGET.exists():
            raise PatchError(f"找不到文件:{TARGET.relative_to(ROOT)}")
        raw = TARGET.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")

        if "coveredTime" in text:
            print("已经改过,没有需要修改的内容。")
            return 0

        for anchor, name in ((START, "getTimeRangeAvgLux 函数开头"), (END, "'更新滤镜'注释")):
            n = text.count(anchor)
            if n != 1:
                raise PatchError(f"期望恰好找到 1 处 {name},实际找到 {n} 处")
        i, j = text.index(START), text.index(END)
        if not i < j:
            raise PatchError("函数位置和预期不一致")
        old_body = text[i:j]
        if "lightHistory.last.apply" not in old_body:
            raise PatchError("原函数的内容和预期不一致(没有找到 lightHistory.last.apply),请把这个函数发给 Claude")
        new_text = text[:i] + NEW_FUNC + text[j:]
    except PatchError as e:
        print(f"\n没有修改任何文件。原因:{e}")
        return 2

    if DRY:
        print("将要修改:\n  - " + str(TARGET.relative_to(ROOT)) + "\n\n这是 --dry-run,没有写入任何文件。")
        return 0
    data = new_text.replace("\n", "\r\n") if crlf else new_text
    TARGET.write_bytes(data.encode("utf-8"))
    print("已修改:\n  - " + str(TARGET.relative_to(ROOT)))
    print("\n接下来:")
    print("  git diff")
    print("  git add -A && git commit -m '修复平均环境光卡在旧数值' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
