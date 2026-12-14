#!/usr/bin/env python3
"""
让滤镜"记住上一次的开/关状态":应用被系统重启(例如 GrapheneOS 更新后优化应用并重启)后,
服务重新连接时按最后一次手动设置的状态恢复,而不是回到关闭。

原理:FilterAccessibilityService 在 onServiceConnected() 里,如果 SpfConfig.FILTER_AUTO_START 为 true
就会自动打开滤镜,通知栏的"开启/关闭"按钮也会写入这个值。但从应用界面等其他入口手动开关滤镜时,
走的是 GlobalStatus.filterOpen / filterClose 这两个入口,它们本身不会写入这个值。
这里让这两个入口也写入:手动打开 -> true,手动关闭 -> false。

注意:息屏淡出、横屏视频自动关闭、服务断开这些"程序自动关闭滤镜"的情况走的是服务内部的
filterClose(),不会改写这个状态,所以不会因为息屏或看视频而变成"关闭"。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_keep_state.py            # 直接修改
    python3 apply_keep_state.py --dry-run  # 只检查,不修改

只会修改 app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt。
可重复运行。想撤销:git checkout -- app
"""
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv
TARGET = ROOT / "app/src/main/java/com/omarea/filter/service/FilterAccessibilityService.kt"

OLD = """        GlobalStatus.filterOpen = Runnable {
            filterOpen()
        }
        GlobalStatus.filterClose = Runnable {
            filterClose()
        }
"""

NEW = """        // 手动开关滤镜时(界面 / 通知 / 快捷方式),记住最后一次的状态。
        // 应用被系统重启后(例如 GrapheneOS 更新后优化应用并重启),服务重新连接时会按这个状态恢复。
        // 息屏淡出、横屏视频等"自动关闭"走的是内部的 filterClose(),不会改写这个状态。
        GlobalStatus.filterOpen = Runnable {
            config.edit().putBoolean(SpfConfig.FILTER_AUTO_START, true).apply()
            filterOpen()
        }
        GlobalStatus.filterClose = Runnable {
            config.edit().putBoolean(SpfConfig.FILTER_AUTO_START, false).apply()
            filterClose()
        }
"""


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1
    if not TARGET.exists():
        print(f"没有修改任何文件。原因:找不到文件 {TARGET.relative_to(ROOT)}")
        return 2

    raw = TARGET.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")

    if "记住最后一次的状态" in text:
        print("已经改过,没有需要修改的内容。")
        return 0
    n = text.count(OLD)
    if n != 1:
        print(f"没有修改任何文件。原因:期望恰好找到 1 处 GlobalStatus.filterOpen / filterClose 的定义,实际找到 {n} 处。")
        print("请把 onServiceConnected() 函数发给 Claude。")
        return 2
    new_text = text.replace(OLD, NEW)

    if DRY:
        print(f"将要修改:\n  - {TARGET.relative_to(ROOT)}\n\n这是 --dry-run,没有写入任何文件。")
        return 0
    TARGET.write_bytes((new_text.replace("\n", "\r\n") if crlf else new_text).encode("utf-8"))
    print(f"已修改:\n  - {TARGET.relative_to(ROOT)}")
    print("\n接下来:\n  git diff\n  git add -A && git commit -m '记住滤镜上一次的开关状态' && git push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
