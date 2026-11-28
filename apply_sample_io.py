#!/usr/bin/env python3
"""
给 ScreenFilter 的"当前样本数据"界面(SampleEditActivity)增加两个按钮:
    导入样本数据 / 导出样本数据

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_sample_io.py            # 直接修改
    python3 apply_sample_io.py --dry-run  # 只检查,不修改

会修改这些文件(全部匹配成功才会写入,任何一处找不到就一个文件都不改):
  1. app/src/main/res/values/strings.xml            新增两个字符串
  2. app/src/main/res/layout/activity_sample_edit.xml  在"清空自定义"上方新增一行两个按钮
  3. app/src/main/java/com/omarea/filter/SampleData.kt   新增 exportJson / checkImportJson / importJson
  4. app/src/main/java/com/omarea/filter/SampleEditActivity.kt  按钮点击、文件选择、导入导出逻辑
  5. build.gradle(根目录)                            在 jcenter() 前加 mavenCentral()(jcenter 已停止维护,防止依赖下载失败)
  6. .github/workflows/Build_APK.yaml               换成能编译这个老项目的 GitHub Actions 工作流

可重复运行:已经改过的地方会自动跳过。想撤销:git checkout -- .
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv

F_STRINGS = ROOT / "app/src/main/res/values/strings.xml"
F_LAYOUT = ROOT / "app/src/main/res/layout/activity_sample_edit.xml"
F_DATA = ROOT / "app/src/main/java/com/omarea/filter/SampleData.kt"
F_ACT = ROOT / "app/src/main/java/com/omarea/filter/SampleEditActivity.kt"
F_ROOT_GRADLE = ROOT / "build.gradle"
F_WORKFLOW = ROOT / ".github/workflows/Build_APK.yaml"


class PatchError(Exception):
    pass


def read(path: Path):
    """读文件,统一成 \\n 处理,并记住原来是不是 CRLF,写回时还原。"""
    if not path.exists():
        raise PatchError(f"找不到文件:{path.relative_to(ROOT)}")
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" in raw)


def unique_index(text: str, anchor: str, label: str) -> int:
    n = text.count(anchor)
    if n != 1:
        raise PatchError(f"{label}:期望恰好找到 1 处锚点,实际找到 {n} 处 -> {anchor.strip()[:50]!r}")
    return text.index(anchor)


def insert_before(text: str, anchor: str, new: str, label: str) -> str:
    i = unique_index(text, anchor, label)
    return text[:i] + new + text[i:]


def insert_after(text: str, anchor: str, new: str, label: str) -> str:
    i = unique_index(text, anchor, label) + len(anchor)
    return text[:i] + new + text[i:]


# ---------------------------------------------------------------- 1. strings.xml
def patch_strings(text: str):
    if 'name="sample_import"' in text:
        return None
    m = re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
    if not m:
        raise PatchError("strings.xml:找不到 smaple_clear")
    ind = m.group(1)
    add = (f'{ind}<string name="sample_import">导入样本数据</string>\n'
           f'{ind}<string name="sample_export">导出样本数据</string>\n')
    return text[:m.end()] + add + text[m.end():]


# ---------------------------------------------------------------- 2. layout
def patch_layout(text: str):
    if "btn_sample_import" in text:
        return None
    idx = unique_index(text, 'android:id="@+id/smaple_clear"', "layout")
    b_start = text.rfind("<Button", 0, idx)
    b_end = text.find("/>", idx)
    if b_start < 0 or b_end < 0:
        raise PatchError("layout:没能识别出'清空自定义'按钮的范围")
    b_line_start = text.rfind("\n", 0, b_start) + 1
    block = text[b_line_start:b_end + 2]            # 整个 <Button .../>,含行首缩进

    if "@string/smaple_clear" not in block or 'style="@style/SceneButton"' not in block:
        raise PatchError("layout:'清空自定义'按钮的属性和预期不一致")

    btn_import = (block.replace("@+id/smaple_clear", "@+id/btn_sample_import")
                       .replace("@string/smaple_clear", "@string/sample_import"))
    btn_export = (block.replace("@+id/smaple_clear", "@+id/btn_sample_export")
                       .replace("@string/smaple_clear", "@string/sample_export")
                       .replace('android:layout_marginStart="16dp"', 'android:layout_marginStart="8dp"'))

    ll_start = text.rfind("<LinearLayout", 0, b_start)
    if ll_start < 0:
        raise PatchError("layout:找不到'清空自定义'所在的 LinearLayout")
    row_line_start = text.rfind("\n", 0, ll_start) + 1
    row_indent = text[row_line_start:ll_start]
    if row_indent.strip():
        raise PatchError("layout:LinearLayout 标签不在行首,无法安全插入")

    i2 = row_indent + "    "
    row = (f'{row_indent}<LinearLayout\n'
           f'{i2}android:layout_width="match_parent"\n'
           f'{i2}android:layout_height="wrap_content"\n'
           f'{i2}android:orientation="horizontal"\n'
           f'{i2}android:paddingLeft="5dp"\n'
           f'{i2}android:paddingRight="5dp">\n\n'
           f'{btn_import}\n\n'
           f'{btn_export}\n'
           f'{row_indent}</LinearLayout>\n\n')
    return text[:row_line_start] + row + text[row_line_start:]


# ---------------------------------------------------------------- 3. SampleData.kt
DATA_METHODS = r'''    /**
     * 导出当前的样本数据(包括自定义的)。内容与应用自己保存的配置文件格式一致。
     */
    fun exportJson(): String {
        val sampleConfig = JSONObject()
        for (sample in samples) {
            sampleConfig.put(sample.key.toString(), sample.value)
        }
        val config = JSONObject()
        config.putOpt("samples", sampleConfig)
        config.put("screenMinLight", this.screenMinLight)
        config.put("filterColor", this.filterColor)
        return config.toString(2)
    }

    /**
     * 解析并校验要导入的 JSON,不会修改现有数据。格式不对时抛出异常。
     * 返回:(样本点, 屏幕最低亮度, 滤镜颜色)
     */
    private fun parseImport(jsonStr: String): Triple<HashMap<Int, Int>, Int, Int> {
        val jsonObject = JSONObject(jsonStr)
        val source = jsonObject.optJSONObject("samples")
                ?: throw IllegalArgumentException("文件里没有 samples 字段,可能不是样本数据文件")

        val newSamples = HashMap<Int, Int>()
        for (key in source.keys()) {
            val lux = key.trim().toIntOrNull()
                    ?: throw IllegalArgumentException("样本点的光照值不是整数:$key")
            if (lux < 0) {
                throw IllegalArgumentException("样本点的光照值不能为负数:$key")
            }
            val value = source.getInt(key)
            newSamples.put(lux, value.coerceIn(FilterViewConfig.FILTER_BRIGHTNESS_MIN, FilterViewConfig.FILTER_BRIGHTNESS_MAX))
        }
        if (newSamples.size < 2) {
            throw IllegalArgumentException("至少需要 2 个样本点")
        }

        var newMinLight = FilterViewConfig.FILTER_BRIGHTNESS_MAX
        val minLightKey = if (jsonObject.has("screenMinLight")) "screenMinLight" else "screentMinLight"
        if (jsonObject.has(minLightKey)) {
            val value = jsonObject.getInt(minLightKey)
            if (value <= FilterViewConfig.FILTER_BRIGHTNESS_MAX && value >= FilterViewConfig.FILTER_BRIGHTNESS_MIN) {
                newMinLight = value
            }
        }
        val newColor = if (jsonObject.has("filterColor")) jsonObject.getInt("filterColor") else Color.BLACK
        return Triple(newSamples, newMinLight, newColor)
    }

    /**
     * 检查导入文件是否有效,返回其中的样本点数量。无效时抛出异常。
     */
    fun checkImportJson(jsonStr: String): Int {
        return parseImport(jsonStr).first.size
    }

    /**
     * 导入样本数据(替换当前的全部样本、屏幕最低亮度和滤镜颜色)。
     * 格式不对时抛出异常,此时不会改动现有数据。
     */
    fun importJson(jsonStr: String) {
        val (newSamples, newMinLight, newColor) = parseImport(jsonStr)
        this.samples.clear()
        this.samples.putAll(newSamples)
        this.screenMinLight = newMinLight
        this.filterColor = newColor
    }

'''


def patch_data(text: str):
    if "fun exportJson(" in text:
        return None
    return insert_before(text, "    fun saveConfig(context: Context) {\n", DATA_METHODS, "SampleData.kt")


# ---------------------------------------------------------------- 4. SampleEditActivity.kt
ACT_IMPORTS = ("import android.content.Intent\n"
               "import android.net.Uri\n"
               "import android.widget.Toast\n"
               "import java.text.SimpleDateFormat\n"
               "import java.util.Date\n"
               "import java.util.Locale\n")

ACT_LISTENERS = r'''        // 导入 / 导出样本数据
        btn_sample_export.setOnClickListener { startSampleExport() }
        btn_sample_import.setOnClickListener { startSampleImport() }

'''

ACT_METHODS = r'''    // ---------------- 样本数据导入 / 导出(JSON 文件,走系统文件选择器,不需要存储权限) ----------------
    private val requestSampleExport = 7101
    private val requestSampleImport = 7102

    private fun startSampleExport() {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "application/json"
        intent.putExtra(Intent.EXTRA_TITLE, "screenfilter_samples_$stamp.json")
        startActivityForResult(intent, requestSampleExport)
    }

    private fun startSampleImport() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        // 部分文件管理器不会把 .json 标成 application/json,所以放宽类型
        intent.type = "*/*"
        intent.putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        startActivityForResult(intent, requestSampleImport)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val uri = data?.data
        if (resultCode != android.app.Activity.RESULT_OK || uri == null) {
            return
        }
        when (requestCode) {
            requestSampleExport -> exportSamplesTo(uri)
            requestSampleImport -> importSamplesFrom(uri)
        }
    }

    private fun exportSamplesTo(uri: Uri) {
        try {
            val text = GlobalStatus.sampleData!!.exportJson()
            val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("无法写入所选文件")
            output.use { it.write(text.toByteArray(Charsets.UTF_8)) }
            Toast.makeText(this, "样本数据已导出", Toast.LENGTH_SHORT).show()
        } catch (ex: Exception) {
            Toast.makeText(this, "导出失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

    private fun importSamplesFrom(uri: Uri) {
        val text: String = try {
            val input = contentResolver.openInputStream(uri)
                    ?: throw IllegalStateException("无法读取所选文件")
            input.use { it.readBytes().toString(Charsets.UTF_8) }.trimStart('\uFEFF')
        } catch (ex: Exception) {
            Toast.makeText(this, "导入失败:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }
        val count: Int = try {
            GlobalStatus.sampleData!!.checkImportJson(text)
        } catch (ex: Exception) {
            Toast.makeText(this, "文件格式不正确:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }

        DialogHelper.confirm(this, getString(R.string.sample_import), "文件中有 $count 个样本点。导入会替换当前的全部样本数据(包括自定义),建议先导出备份。是否继续?", {
            try {
                GlobalStatus.sampleData!!.importJson(text)
                GlobalStatus.sampleData!!.saveConfig(applicationContext)
                hasChange = false
                updateChart()
                setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())
                Toast.makeText(this@SampleEditActivity, "已导入 $count 个样本点", Toast.LENGTH_SHORT).show()
            } catch (ex: Exception) {
                Toast.makeText(this@SampleEditActivity, "导入失败:" + ex.message, Toast.LENGTH_LONG).show()
            }
        })
    }

'''


def patch_activity(text: str):
    if "startSampleExport" in text:
        return None
    if "override fun onActivityResult" in text:
        raise PatchError("SampleEditActivity.kt:已经有 onActivityResult,需要手动合并")

    # 1) import
    anchor = "import android.content.SharedPreferences\n"
    unique_index(text, anchor, "Activity imports")
    to_add = "".join(line + "\n" for line in ACT_IMPORTS.splitlines() if (line + "\n") not in text)
    text = insert_after(text, anchor, to_add, "Activity imports")
    # 2) 按钮点击
    text = insert_before(text, "        // 屏幕最低亮度调整\n", ACT_LISTENERS, "Activity listeners")
    # 3) 方法
    text = insert_before(text, "    private fun restartFilter() {\n", ACT_METHODS, "Activity methods")
    return text


# ---------------------------------------------------------------- 5. 根 build.gradle
def patch_root_gradle(text: str):
    if "mavenCentral()" in text or "jcenter()" not in text:
        return None
    return re.sub(r"^([ \t]*)jcenter\(\)[ \t]*$", r"\1mavenCentral()\n\1jcenter()", text, flags=re.M)


# ---------------------------------------------------------------- 6. 工作流
WORKFLOW = r"""name: Build APK

on:
  push:
    branches: [ master ]
    tags: [ 'v*' ]        # 打 tag(如 v1.0)时自动发布到 Releases
  workflow_dispatch:       # 允许在 Actions 页面手动点击运行

permissions:
  contents: write          # 仅"打 tag 发布 Release"这一步需要

jobs:
  build:
    runs-on: ubuntu-latest
    env:
      # 可选:固定的 debug 签名(见下方"稳定签名"步骤)。没设置这个 Secret 也能正常编译。
      DEBUG_KEYSTORE_BASE64: ${{ secrets.DEBUG_KEYSTORE_BASE64 }}

    steps:
      - name: Checkout
        uses: actions/checkout@v4

      # 按项目的 Gradle 版本选 JDK(老 Gradle 跑在太新的 JDK 上会报 Groovy / Java7 初始化错误):
      #   Gradle < 7.0  -> JDK 8
      #   Gradle 7.0-7.2 -> JDK 11
      #   Gradle >= 7.3 -> JDK 17
      - name: Pick JDK version from Gradle wrapper
        id: jdk
        run: |
          ver=$(sed -n 's/.*gradle-\([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p' gradle/wrapper/gradle-wrapper.properties 2>/dev/null | head -n1 || true)
          jdk=17
          if [ -n "$ver" ]; then
            major=${ver%%.*}; minor=${ver#*.}
            if [ "$major" -lt 7 ]; then
              jdk=8
            elif [ "$major" -eq 7 ] && [ "$minor" -lt 3 ]; then
              jdk=11
            fi
          fi
          echo "Gradle '${ver:-unknown}' -> JDK $jdk"
          echo "version=$jdk" >> "$GITHUB_OUTPUT"

      # Gradle 缓存直接用 setup-java 自带的(v4 用的是新缓存服务,不会再报 400)。
      # 项目的 Gradle 很老,所以不用 setup-gradle,避免它注入的初始化脚本带来兼容问题。
      - name: Set up JDK
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: ${{ steps.jdk.outputs.version }}
          cache: gradle

      - name: Make gradlew executable
        run: chmod +x gradlew

      # app/build.gradle 里的 signingConfigs 指向 Windows 的 D:/omoarea.jks,
      # debug / release 构建都没有引用它,但在 CI 上配置它会让整个构建失败。
      # 所以只在 CI 里临时去掉这一段(不会改动仓库里的文件)。
      - name: Drop unused signingConfigs block (CI only)
        run: |
          python3 - <<'PY'
          import pathlib, re
          p = pathlib.Path('app/build.gradle')
          s = p.read_text(encoding='utf-8')
          n = re.sub(r'\n[ \t]*signingConfigs\s*\{[^{}]*\{[^{}]*\}\s*\}[ \t]*', '\n', s, count=1)
          print('signingConfigs block removed' if n != s else 'signingConfigs block not found, nothing changed')
          p.write_text(n, encoding='utf-8')
          PY

      # 打印实际使用的 Java / Gradle 版本,出问题时方便排查
      - name: Show versions
        run: |
          java -version
          ./gradlew --version

      # 稳定签名:每次 CI 运行都是全新环境,默认会生成一把新的 debug 密钥,
      # 导致新旧 APK 签名不一致、无法覆盖安装(必须先卸载,数据会丢)。
      # 设置了 DEBUG_KEYSTORE_BASE64 后,每次都用同一把密钥签名。
      - name: Restore fixed debug keystore (optional)
        if: env.DEBUG_KEYSTORE_BASE64 != ''
        run: |
          mkdir -p ~/.android
          echo "$DEBUG_KEYSTORE_BASE64" | base64 -d > ~/.android/debug.keystore

      - name: Build debug APK
        run: ./gradlew assembleDebug --stacktrace

      - name: Upload APK artifact
        uses: actions/upload-artifact@v4
        with:
          name: ScreenFilter-debug-apk
          path: '**/build/outputs/apk/debug/*.apk'
          if-no-files-found: error

      - name: Publish to GitHub Releases (tags only)
        if: startsWith(github.ref, 'refs/tags/v')
        uses: softprops/action-gh-release@v2
        with:
          files: '**/build/outputs/apk/debug/*.apk'
"""


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1

    plan = [
        (F_STRINGS, patch_strings, "strings.xml"),
        (F_LAYOUT, patch_layout, "activity_sample_edit.xml"),
        (F_DATA, patch_data, "SampleData.kt"),
        (F_ACT, patch_activity, "SampleEditActivity.kt"),
        (F_ROOT_GRADLE, patch_root_gradle, "build.gradle"),
    ]

    results = []   # (path, new_text, crlf, label)
    skipped = []
    try:
        for path, fn, label in plan:
            text, crlf = read(path)
            new = fn(text)
            if new is None:
                skipped.append(label)
            else:
                results.append((path, new, crlf, label))
    except PatchError as e:
        print(f"\n没有修改任何文件。原因:{e}")
        print("请把这条信息(以及对应文件的内容)发给 Claude。")
        return 2

    wf_changed = (not F_WORKFLOW.exists()) or \
        F_WORKFLOW.read_bytes().decode("utf-8").replace("\r\n", "\n") != WORKFLOW

    if results or wf_changed:
        print("将要修改:" if DRY else "已修改:")
        for path, _, _, label in results:
            print(f"  - {path.relative_to(ROOT)}")
        if wf_changed:
            print(f"  - {F_WORKFLOW.relative_to(ROOT)}  (替换为新的构建工作流)")
    if skipped:
        print("已经改过,跳过:" + "、".join(skipped))
    if not results and not wf_changed:
        print("没有需要修改的内容,全部已经是最新状态。")
        return 0

    if DRY:
        print("\n这是 --dry-run,没有写入任何文件。")
        return 0

    for path, new, crlf, _ in results:
        data = new.replace("\n", "\r\n") if crlf else new
        path.write_bytes(data.encode("utf-8"))
    if wf_changed:
        F_WORKFLOW.parent.mkdir(parents=True, exist_ok=True)
        F_WORKFLOW.write_bytes(WORKFLOW.encode("utf-8"))

    # 提醒:工作流目录里如果还有别的 yml/yaml,会同时触发、互相干扰
    others = [p.name for p in F_WORKFLOW.parent.glob("*.y*ml") if p.name != F_WORKFLOW.name]
    if others:
        print("\n注意:.github/workflows 里还有这些文件,会和新工作流同时运行,建议删除:")
        for n in others:
            print(f"  git rm .github/workflows/{n}")

    print("\n完成。接下来:")
    print("  git diff                      # 看看改了什么")
    print("  git add -A && git commit -m '增加样本数据导入/导出,修复 CI' && git push")
    print("  然后到 GitHub 的 Actions 页面看编译结果。")
    return 0


if __name__ == "__main__":
    sys.exit(main())