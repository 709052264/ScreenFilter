#!/usr/bin/env python3
"""
把样本数据直接写进源码里的"官方样本"文件(app/src/main/assets 下的 json),编译出来的 APK 就自带这套样本。

应用读取样本的规则(来自 SampleData.kt):
  1. 手机上如果已经有你自己保存过的自定义样本,优先用自定义的;
  2. 否则用"官方样本":AMOLED 屏先找 assets/for_<机型>.json,没有就用 assets/oled.json;LCD 屏用 assets/lcd.json。
所以改了这些文件之后:全新安装会直接用新样本;已经安装的应用,在界面上点一次"清空自定义"就会换成新样本。

用法(在仓库根目录,有 settings.gradle 的那一层):

  python3 bake_samples.py --list                         # 看看有哪些官方样本文件,以及它们现在的内容
  python3 bake_samples.py 导出的样本.json --dry-run       # 先看会改什么,不写入
  python3 bake_samples.py 导出的样本.json                 # 默认写入 oled.json
  python3 bake_samples.py 导出的样本.json --target oled.json --target lcd.json
  python3 bake_samples.py 导出的样本.json --device husky  # 写入 for_husky.json(husky = 你手机的 Build.PRODUCT)
  python3 bake_samples.py --anchors "0:5,3:9,100:15,1500:45,10000:85"   # 不用导出文件,直接给关键点(光照:亮度%)

输入文件可以是应用"导出样本数据"的文件,也可以是"备份所有设置"的文件。
可选参数:
  --points N      补成多少个点,默认 40
  --strength S    平滑程度 0~1,默认 0.7(见 smooth_samples.py 的说明);
  --no-smooth     不做平滑,样本点原样写入
  --with-min-light  同时用输入文件里的"最低硬件亮度"覆盖目标文件里的 screenMinLight
  --with-color      同时用输入文件里的滤镜颜色覆盖目标文件里的 filterColor

只会替换目标文件里的 samples;文件里其他字段(screenMinLight、screenMinLightDC、filterColor ……)原样保留。
新建文件时会带上 screenMinLight(应用读取官方样本时必须有这个字段,没有的话整份样本会读取失败)。
只用 Python 标准库。想撤销:git checkout -- app
"""
import argparse
import bisect
import json
import math
import re
import sys
from pathlib import Path

BRIGHTNESS_MIN = 1      # 样本亮度的取值范围(千分比,界面上显示为 0.1% ~ 100%)
BRIGHTNESS_MAX = 1000


def die(msg):
    print("错误:" + msg)
    sys.exit(2)


# ---------------------------------------------------------------- 读取
def load_points(args):
    """返回 (点列表[(lux, 千分比亮度)], 额外字段 dict)"""
    extra = {}
    if args.anchors:
        pts = {}
        for item in args.anchors.split(","):
            item = item.strip()
            if not item:
                continue
            try:
                lux_s, pct_s = item.split(":")
                lux = int(float(lux_s))
                pts[lux] = int(round(float(pct_s) * 10))
            except ValueError:
                die(f"关键点格式不对:{item!r},应该是 光照:百分比,例如 100:15")
        points = sorted(pts.items())
    else:
        if not args.input:
            die("请给出样本文件,或者用 --anchors 直接给关键点(见 --help)")
        try:
            with open(args.input, encoding="utf-8-sig") as f:
                obj = json.load(f)
        except (OSError, ValueError) as e:
            die(f"读取 {args.input} 失败:{e}")
        if isinstance(obj, dict) and isinstance(obj.get("sampleData"), dict):
            obj = obj["sampleData"]          # "备份所有设置"导出的文件
        samples = obj.get("samples") if isinstance(obj, dict) else None
        if not isinstance(samples, dict):
            die("文件里没有 samples 字段,不是样本数据文件")
        pts = {}
        for k, v in samples.items():
            try:
                lux = int(str(k).strip())
                pts[lux] = int(v)
            except ValueError:
                die(f"样本点无效:{k!r}: {v!r}")
        points = sorted(pts.items())
        for key in ("screenMinLight", "filterColor"):
            if key in obj:
                extra[key] = obj[key]
    if len(points) < 2:
        die("至少需要 2 个样本点")
    if points[0][0] < 0:
        die("光照不能是负数")
    return points, extra


# ---------------------------------------------------------------- PCHIP(保形单调三次插值)
def _end_slope(h0, h1, d0, d1):
    s = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
    if s * d0 <= 0:
        return 0.0
    if d0 * d1 <= 0 and abs(s) > 3 * abs(d0):
        return 3 * d0
    return s


def pchip_slopes(x, y):
    n = len(x)
    h = [x[i + 1] - x[i] for i in range(n - 1)]
    d = [(y[i + 1] - y[i]) / h[i] for i in range(n - 1)]
    if n == 2:
        return [d[0], d[0]]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1 = 2 * h[i] + h[i - 1]
            w2 = h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    m[0] = _end_slope(h[0], h[1], d[0], d[1])
    m[-1] = _end_slope(h[-1], h[-2], d[-1], d[-2])
    return m


def pchip_eval(x, y, m, t):
    i = bisect.bisect_right(x, t) - 1
    i = max(0, min(i, len(x) - 2))
    h = x[i + 1] - x[i]
    s = (t - x[i]) / h
    h00 = 2 * s ** 3 - 3 * s ** 2 + 1
    h10 = s ** 3 - 2 * s ** 2 + s
    h01 = -2 * s ** 3 + 3 * s ** 2
    h11 = s ** 3 - s ** 2
    return h00 * y[i] + h10 * h * m[i] + h01 * y[i + 1] + h11 * h * m[i + 1]


# ---------------------------------------------------------------- 重采样
def smooth(points, n_points, strength=1.0):
    lux = [p[0] for p in points]
    val = [float(p[1]) for p in points]
    x = [math.log10(l + 1) for l in lux]       # 对数光照坐标
    m = pchip_slopes(x, val)

    x0, x1 = x[0], x[-1]
    grid = {l for l in lux}                     # 先保留所有原始点
    for k in range(n_points):
        t = x0 + (x1 - x0) * k / (n_points - 1)
        grid.add(int(round(10 ** t - 1)))
    grid = sorted(g for g in grid if lux[0] <= g <= lux[-1])

    out = []
    prev = None
    for g in grid:
        smooth_v = pchip_eval(x, val, m, math.log10(g + 1))      # 对数坐标下的平滑曲线
        linear_v = app_interp(points, g)                        # 原来应用里按 lux 线性插值得到的值
        v = int(round((1 - strength) * linear_v + strength * smooth_v))
        v = max(BRIGHTNESS_MIN, min(BRIGHTNESS_MAX, v))
        if prev is not None and v <= prev:       # 应用里的样本要求亮度随光照严格递增
            v = prev + 1
        if v > BRIGHTNESS_MAX:                   # 已经顶到上限,后面的点没有意义
            break
        out.append((g, v))
        prev = v
    return out


def kink(points):
    """相邻两段在对数光照坐标下的斜率之差的最大值(千分比/十倍光照),越小越平滑"""
    xs = [math.log10(l + 1) for l, _ in points]
    sl = [(points[i + 1][1] - points[i][1]) / (xs[i + 1] - xs[i]) for i in range(len(points) - 1)
          if xs[i + 1] > xs[i]]
    return max((abs(sl[i + 1] - sl[i]) for i in range(len(sl) - 1)), default=0.0)


def app_interp(points, lux):
    """和应用里 SampleData.getVitualSample 一样:相邻样本点之间按光照线性插值,两端取端点值"""
    if lux <= points[0][0]:
        return points[0][1]
    if lux >= points[-1][0]:
        return points[-1][1]
    for (l0, v0), (l1, v1) in zip(points, points[1:]):
        if l0 <= lux <= l1:
            return v0 if l1 == l0 else v0 + (v1 - v0) * (lux - l0) / (l1 - l0)



# ---------------------------------------------------------------- 找 assets 目录
def find_assets(root: Path) -> Path:
    default = root / "app/src/main/assets"
    if default.is_dir():
        return default
    for p in root.rglob("assets"):
        if p.is_dir() and "build" not in p.relative_to(root).parts and (p / "oled.json").exists():
            return p
    die("找不到 assets 目录(应该有 oled.json),请在仓库根目录运行")


def read_json(path: Path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def describe(path: Path) -> str:
    try:
        obj = read_json(path)
        samples = obj.get("samples", {})
        lux = sorted(int(k) for k in samples)
        keys = [k for k in obj if k != "samples"]
        extra = ", ".join(f"{k}={obj[k]}" for k in keys)
        rng = f"{lux[0]}~{lux[-1]} lux" if lux else "无样本"
        return f"{len(samples)} 个样本点({rng});{extra}"
    except Exception as e:  # noqa
        return f"(读取失败:{e})"


def list_assets(assets: Path):
    files = sorted(assets.glob("*.json"))
    print(f"assets 目录:{assets}")
    for f in files:
        print(f"  {f.name:28s} {describe(f)}")
    dev = [f.name for f in files if f.name.startswith("for_")]
    print("\n应用选择官方样本的规则:AMOLED 屏 -> for_<机型>.json(没有就用 oled.json);LCD 屏 -> lcd.json")
    if dev:
        print("注意:下面这些机型专用文件,在对应机型上优先于 oled.json:" + "、".join(dev))


def main():
    ap = argparse.ArgumentParser(description="把样本数据写进 assets 里的官方样本文件")
    ap.add_argument("input", nargs="?", help="应用导出的样本文件(或\"备份所有设置\"文件)")
    ap.add_argument("--anchors", help='直接给关键点,例如 "0:5,100:15,1500:45"(光照:亮度百分比)')
    ap.add_argument("--target", action="append", help="写入哪个文件(assets 目录下的文件名),可重复;默认 oled.json")
    ap.add_argument("--device", help="机型(Build.PRODUCT),写入 for_<机型>.json")
    ap.add_argument("--points", type=int, default=40)
    ap.add_argument("--strength", type=float, default=0.7)
    ap.add_argument("--no-smooth", action="store_true")
    ap.add_argument("--with-min-light", action="store_true")
    ap.add_argument("--with-color", action="store_true")
    ap.add_argument("--list", action="store_true", help="列出官方样本文件后退出")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    root = Path.cwd()
    if not (root / "settings.gradle").exists() and not (root / "settings.gradle.kts").exists():
        die("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本")
    assets = find_assets(root)

    if args.list:
        list_assets(assets)
        return 0
    if not 8 <= args.points <= 200:
        die("--points 需要在 8 到 200 之间")
    if not 0 <= args.strength <= 1:
        die("--strength 需要在 0 到 1 之间")

    points, extra = load_points(args)
    if args.no_smooth:
        out = [(l, max(BRIGHTNESS_MIN, min(BRIGHTNESS_MAX, v))) for l, v in points]
    else:
        out = smooth(points, args.points, args.strength)
    if len(out) < 2:
        die("整理后的点太少,请检查输入")
    new_samples = {str(l): v for l, v in out}

    names = list(args.target or [])
    if args.device:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.device):
            die("--device 只能包含字母、数字、下划线、点和横线")
        names.append(f"for_{args.device}.json")
    if not names:
        names = ["oled.json"]

    # 先全部处理好,再一起写入
    plans = []
    for name in dict.fromkeys(names):
        if "/" in name or "\\" in name or not name.endswith(".json"):
            die(f"--target 需要是 assets 目录下的 .json 文件名:{name}")
        path = assets / name
        if path.exists():
            try:
                obj = read_json(path)
            except (OSError, ValueError) as e:
                die(f"读取 {name} 失败:{e}")
            if not isinstance(obj, dict):
                die(f"{name} 的内容不是 JSON 对象")
            created = False
        else:
            obj, created = {}, True
        obj["samples"] = new_samples
        # 应用读取官方样本时必须有 screenMinLight,没有的话整份样本读取失败
        if "screenMinLight" not in obj or args.with_min_light:
            obj["screenMinLight"] = extra.get("screenMinLight", obj.get("screenMinLight", BRIGHTNESS_MAX))
        if args.with_color and "filterColor" in extra:
            obj["filterColor"] = extra["filterColor"]
        elif created and "filterColor" in extra:
            obj["filterColor"] = extra["filterColor"]
        plans.append((path, obj, created))

    print(f"样本:{len(points)} 个点 -> {len(out)} 个点" + ("(未平滑)" if args.no_smooth else f"(平滑程度 {args.strength})"))
    for path, obj, created in plans:
        print(f"  {'新建' if created else '更新'} {path.relative_to(root)}  (screenMinLight={obj['screenMinLight']})")
    others = [f.name for f in assets.glob("for_*.json") if f.name not in {p.name for p, _, _ in plans}]
    if others and not args.device:
        print("提示:assets 里还有机型专用文件 " + "、".join(others) + ",在对应机型上它们优先于 oled.json;"
              "如果你的手机是其中之一,请用 --target 指定它(用 --list 查看)。")
    if args.dry_run:
        print("\n这是 --dry-run,没有写入任何文件。")
        return 0

    for path, obj, _ in plans:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n完成。接下来:")
    print("  git diff --stat")
    print("  git add -A && git commit -m '更新官方样本数据' && git push")
    print("  装上新 APK 后,在\"当前样本数据\"界面点一次\"清空自定义\",就会换成这套样本(全新安装则直接使用)。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
