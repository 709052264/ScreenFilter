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
  6. app/build.gradle                                 把指向 D:/omoarea.jks 的旧签名配置(在 Linux 上会让构建失败)
                                                      换成从环境变量读取的正式版签名配置,release 构建自动使用
  7. .github/workflows/Build_APK.yaml               换成能编译这个老项目、并支持正式版签名的 GitHub Actions 工作流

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
F_APP_GRADLE = ROOT / "app/build.gradle"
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


# ---------------------------------------------------------------- 6. app/build.gradle 正式版签名
OLD_SIGNING_RE = re.compile(r"^([ \t]*)signingConfigs\s*\{[^{}]*\{[^{}]*\}\s*\}[ \t]*\n", re.M)

SIGNING_BLOCK = r"""signingConfigs {
    // 正式版签名:由 CI 通过环境变量传入(见 .github/workflows/Build_APK.yaml)。
    // 本地没有设置 KEYSTORE_PATH 时不签名,debug 构建不受影响。
    release {
        def keystorePath = System.getenv("KEYSTORE_PATH")
        if (keystorePath) {
            storeFile file(keystorePath)
            storeType(System.getenv("KEYSTORE_TYPE") ?: "jks")
            storePassword System.getenv("KEY_STORE_PASSWORD")
            keyAlias System.getenv("KEY_ALIAS")
            keyPassword System.getenv("KEY_PASSWORD")
        }
    }
}
"""

RELEASE_USE = r"""if (System.getenv("KEYSTORE_PATH")) {
    signingConfig signingConfigs.release
}
"""


def indent_block(block: str, ind: str) -> str:
    return "".join((ind + line if line.strip() else line) for line in block.splitlines(True))


def patch_app_gradle(text: str):
    if "KEYSTORE_PATH" in text:
        return None
    m = OLD_SIGNING_RE.search(text)
    if not m:
        raise PatchError("app/build.gradle:找不到原来的 signingConfigs 块")
    text = text[:m.start()] + indent_block(SIGNING_BLOCK, m.group(1)) + text[m.end():]

    m2 = re.search(r"buildTypes\s*\{\s*release\s*\{[ \t]*\n([ \t]*)", text)
    if not m2:
        raise PatchError("app/build.gradle:找不到 buildTypes { release { 的位置")
    return text[:m2.start(1)] + indent_block(RELEASE_USE, m2.group(1)) + text[m2.start(1):]


# ---------------------------------------------------------------- 7. 工作流
WORKFLOW = r"""name: Build APK

on:
  push:
    branches: [ master ]
    tags: [ 'v*' ]        # 打 tag(如 v1.0)时自动发布到 Releases
  workflow_dispatch:       # 在 Actions 页面手动运行,可以选 release(正式版)或 debug
    inputs:
      build_type:
        description: '构建类型'
        type: choice
        options:
          - release
          - debug
        default: release

permissions:
  contents: write          # 仅"打 tag 发布 Release"这一步需要

jobs:
  build:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout
        uses: actions/checkout@v4

      # 默认构建正式版(release);只有手动运行并选了 debug 才构建调试版
      - name: Decide build type
        id: bt
        env:
          INPUT_BUILD_TYPE: ${{ inputs.build_type }}
        run: |
          type=release
          if [ "$GITHUB_EVENT_NAME" = "workflow_dispatch" ] && [ "$INPUT_BUILD_TYPE" = "debug" ]; then
            type=debug
          fi
          echo "Build type: $type"
          echo "type=$type" >> "$GITHUB_OUTPUT"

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

      - name: Set up JDK
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: ${{ steps.jdk.outputs.version }}
          cache: gradle

      - name: Make gradlew executable
        run: chmod +x gradlew

      # ---------------- 正式版签名 ----------------
      # 需要在仓库 Settings -> Secrets and variables -> Actions 里添加:
      #   SIGNING_KEY         keystore 文件的 base64 内容
      #   KEY_ALIAS           密钥别名
      #   KEY_STORE_PASSWORD  keystore 密码
      #   KEY_PASSWORD        密钥密码
      - name: Prepare release keystore
        if: steps.bt.outputs.type == 'release'
        env:
          SIGNING_KEY: ${{ secrets.SIGNING_KEY }}
          KEY_ALIAS: ${{ secrets.KEY_ALIAS }}
          KEY_STORE_PASSWORD: ${{ secrets.KEY_STORE_PASSWORD }}
          KEY_PASSWORD: ${{ secrets.KEY_PASSWORD }}
        run: |
          for v in SIGNING_KEY KEY_ALIAS KEY_STORE_PASSWORD KEY_PASSWORD; do
            if [ -z "${!v}" ]; then
              echo "::error::缺少仓库 Secret: $v(Settings -> Secrets and variables -> Actions)"
              exit 1
            fi
          done

          keystore="$RUNNER_TEMP/release.keystore"
          # 去掉可能混进去的空格 / 换行 / 回车再解码
          printf '%s' "$SIGNING_KEY" | tr -d ' \r\n' | base64 -d > "$keystore"

          # 自动判断 keystore 类型(新版 keytool 默认生成 PKCS12,老的是 JKS),顺便校验密码和别名
          type=""
          for t in PKCS12 JKS; do
            if keytool -list -keystore "$keystore" -storetype "$t" -storepass:env KEY_STORE_PASSWORD -alias "$KEY_ALIAS" > /dev/null 2>&1; then
              type="$t"
              break
            fi
          done
          if [ -z "$type" ]; then
            echo "::error::无法打开 keystore:请检查 SIGNING_KEY 是否是完整的 base64、KEY_ALIAS 和 KEY_STORE_PASSWORD 是否正确"
            exit 1
          fi
          echo "Keystore type: $type"
          echo "KEYSTORE_PATH=$keystore" >> "$GITHUB_ENV"
          echo "KEYSTORE_TYPE=$type" >> "$GITHUB_ENV"

      - name: Show versions
        run: |
          java -version
          ./gradlew --version

      # -x lintVitalRelease:跳过 release 构建自带的 lint 检查,
      # 避免缺少翻译之类的 lint 问题挡住打包
      - name: Build release APK
        if: steps.bt.outputs.type == 'release'
        env:
          KEY_ALIAS: ${{ secrets.KEY_ALIAS }}
          KEY_STORE_PASSWORD: ${{ secrets.KEY_STORE_PASSWORD }}
          KEY_PASSWORD: ${{ secrets.KEY_PASSWORD }}
        run: ./gradlew assembleRelease -x lintVitalRelease --stacktrace

      - name: Verify release APK is signed
        if: steps.bt.outputs.type == 'release'
        run: |
          apk=$(ls app/build/outputs/apk/release/*.apk | head -n1)
          echo "APK: $apk"
          case "$apk" in
            *unsigned*) echo "::error::release APK 没有被签名(文件名带 unsigned)"; exit 1 ;;
          esac
          keytool -printcert -jarfile "$apk" | head -n 12

      - name: Build debug APK
        if: steps.bt.outputs.type == 'debug'
        run: ./gradlew assembleDebug --stacktrace

      - name: Upload APK artifact
        uses: actions/upload-artifact@v4
        with:
          name: ScreenFilter-${{ steps.bt.outputs.type }}-apk
          path: 'app/build/outputs/apk/${{ steps.bt.outputs.type }}/*.apk'
          if-no-files-found: error

      - name: Publish to GitHub Releases (tags only)
        if: startsWith(github.ref, 'refs/tags/v') && steps.bt.outputs.type == 'release'
        uses: softprops/action-gh-release@v2
        with:
          files: 'app/build/outputs/apk/release/*.apk'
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
        (F_ROOT_GRADLE, patch_root_gradle, "build.gradle(根目录)"),
        (F_APP_GRADLE, patch_app_gradle, "app/build.gradle"),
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