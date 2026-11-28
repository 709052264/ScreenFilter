#!/usr/bin/env python3
"""
在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 collect_sample_code.py

它会自动找出"当前样本数据"这个界面相关的代码(布局、Activity、保存自定义样本的类),
以及 CI 相关配置,合并写入 sample_code_dump.txt。把这个文件上传/粘贴给 Claude 即可。

只读取源码和配置文件(.kt .java .xml .gradle .kts .properties .yml),不会修改任何文件,
也不会读取签名密钥、.env 等内容。
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
OUT = ROOT / "sample_code_dump.txt"

MAX_FILE_BYTES = 40_000      # 单个文件最多收多少字节
MAX_TOTAL_BYTES = 300_000    # 总共最多收多少字节
SKIP_DIRS = {".git", "build", ".gradle", ".idea", "node_modules", ".cxx", "captures"}
TEXT_EXT = {".kt", ".java", ".xml", ".gradle", ".kts", ".properties", ".yml", ".yaml"}
CODE_EXT = {".kt", ".java"}

# 截图里界面上的文字,用来定位界面
KEYWORDS = ["清空自定义", "当前样本数据", "样本说明", "最低屏幕亮度", "滤镜颜色"]
# 判断一个类是不是在存取数据
STORAGE_PAT = re.compile(
    r"getSharedPreferences|getDefaultSharedPreferences|SharedPreferences|openFileOutput|"
    r"filesDir|FileOutputStream|JSONArray|JSONObject|TreeMap|@Entity|SQLiteOpenHelper|Room\.")
STORAGE_LINE_PAT = re.compile(
    r"getSharedPreferences|getDefaultSharedPreferences|openFileOutput|filesDir|"
    r"FileOutputStream|@Entity|SQLiteOpenHelper|Room\.databaseBuilder")


def iter_files():
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.suffix.lower() in TEXT_EXT:
            yield p


def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def main():
    if not (ROOT / "settings.gradle").exists() and not (ROOT / "settings.gradle.kts").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        sys.exit(1)

    files = list(iter_files())
    text = {p: read(p) for p in files}
    code_files = [p for p in files if p.suffix.lower() in CODE_EXT]

    picked = {}  # Path -> 原因

    def add(p: Path, why: str):
        if p not in picked:
            picked[p] = why

    # 1) 构建 / CI 配置
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        name = p.name
        if rel.startswith(".github/workflows/"):
            add(p, "CI 工作流")
        elif name in ("settings.gradle", "settings.gradle.kts", "gradle.properties",
                      "gradle-wrapper.properties"):
            add(p, "构建配置")
        elif name in ("build.gradle", "build.gradle.kts"):
            add(p, "构建配置")
        elif name == "AndroidManifest.xml":
            add(p, "清单文件")

    # 2) 按界面文字定位
    string_names = set()
    for p in files:
        t = text[p]
        if any(k in t for k in KEYWORDS):
            add(p, "含界面文字")
            if p.suffix.lower() == ".xml" and p.parent.name.startswith("values"):
                for m in re.finditer(r'<string\s+name="([^"]+)"[^>]*>([^<]*)</string>', t):
                    if any(k in m.group(2) for k in KEYWORDS):
                        string_names.add(m.group(1))

    # 3) 引用了这些字符串资源的布局 / 代码
    for name in string_names:
        for p in files:
            t = text[p]
            if f"@string/{name}" in t or f"R.string.{name}" in t:
                add(p, f"引用字符串 {name}")

    # 4) 这些布局被哪些代码使用(R.layout.xxx 或 ViewBinding)
    layouts = [p for p, why in list(picked.items())
               if p.parent.name.startswith("layout") and p.suffix.lower() == ".xml"]
    for lay in layouts:
        stem = lay.stem
        camel = "".join(w.capitalize() for w in stem.split("_"))
        for p in code_files:
            t = text[p]
            if f"R.layout.{stem}" in t or f"{camel}Binding" in t:
                add(p, f"使用布局 {stem}")

    # 5) 界面代码里引用的、并且在存取数据的类(往下追一层)
    stems = {p.stem: p for p in code_files if len(p.stem) >= 4}
    screen_code = [p for p, why in list(picked.items()) if p.suffix.lower() in CODE_EXT]
    for sc in screen_code:
        t = text[sc]
        for ident in set(re.findall(r"\b[A-Z][A-Za-z0-9_]{3,}\b", t)):
            q = stems.get(ident)
            if q and q not in picked and STORAGE_PAT.search(text[q]):
                add(q, f"被 {sc.name} 引用且在存取数据")

    # 6) 兜底:文件名里带 sample / curve / lux / light / brightness 的
    for p in code_files:
        if re.search(r"sample|curve|lux|light|brightness", p.stem, re.I):
            add(p, "文件名相关")

    # 存取位置汇总
    storage_hits = []
    for p in code_files:
        for i, line in enumerate(text[p].splitlines(), 1):
            if STORAGE_LINE_PAT.search(line):
                storage_hits.append(f"{p.relative_to(ROOT).as_posix()}:{i}: {line.strip()}")

    # 输出
    total = 0
    parts = []
    parts.append("# 文件清单(所有 .kt/.java)\n" + "\n".join(
        p.relative_to(ROOT).as_posix() for p in sorted(code_files))[:12_000])
    parts.append("# 存取数据的位置\n" + ("\n".join(storage_hits[:120]) or "(没找到)"))

    for p, why in picked.items():
        t = text[p]
        if len(t.encode("utf-8")) > MAX_FILE_BYTES:
            t = t[:MAX_FILE_BYTES] + "\n...(文件过长,已截断)"
        block = f"===== {p.relative_to(ROOT).as_posix()}  [{why}] =====\n{t}\n"
        if total + len(block) > MAX_TOTAL_BYTES:
            parts.append(f"===== {p.relative_to(ROOT).as_posix()}  [{why}] =====\n(总量超限,已跳过)\n")
            continue
        total += len(block)
        parts.append(block)

    OUT.write_text("\n\n".join(parts), encoding="utf-8")

    print(f"已生成 {OUT.name}({OUT.stat().st_size // 1024} KB),收集了 {len(picked)} 个文件:")
    for p, why in picked.items():
        print(f"  - {p.relative_to(ROOT).as_posix()}  [{why}]")
    if not string_names and not any("含界面文字" == w for w in picked.values()):
        print("\n注意:没有按界面文字(清空自定义 等)找到文件,只按文件名兜底了一部分,"
              "这种情况请把结果一并告诉 Claude。")
    print(f"\n请把 {OUT.name} 上传给 Claude(或打开后复制粘贴)。")


if __name__ == "__main__":
    main()
