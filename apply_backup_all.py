#!/usr/bin/env python3
"""
在"当前样本数据"界面(SampleEditActivity)的"清空自定义"下方,增加两个按钮:
    备份所有设置 / 恢复所有设置
备份内容:全部设置(SpfConfig.FILTER_SPF 里的所有配置项)+ 样本数据(含自定义、屏幕最低亮度、滤镜颜色),
保存成一个 JSON 文件。

前提:已经运行过 apply_sample_io.py(界面上已经有"导入/导出样本数据"按钮)。

在仓库根目录(有 settings.gradle 的那一层)运行:

    python3 apply_backup_all.py            # 直接修改
    python3 apply_backup_all.py --dry-run  # 只检查,不修改

会修改/新增这些文件(全部匹配成功才会写入,任何一处找不到就一个文件都不改):
  1. app/src/main/res/values/strings.xml                 新增两个字符串
  2. app/src/main/res/layout/activity_sample_edit.xml    在"清空自定义"下方新增一行两个按钮
  3. app/src/main/java/com/omarea/filter/SettingsBackup.kt   新增:备份/恢复的逻辑
  4. app/src/main/java/com/omarea/filter/SampleEditActivity.kt   按钮点击、文件选择、恢复后的刷新

可重复运行:已经改过的地方会自动跳过。想撤销:git checkout -- . && git clean -fd app
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
DRY = "--dry-run" in sys.argv

F_STRINGS = ROOT / "app/src/main/res/values/strings.xml"
F_LAYOUT = ROOT / "app/src/main/res/layout/activity_sample_edit.xml"
F_ACT = ROOT / "app/src/main/java/com/omarea/filter/SampleEditActivity.kt"
F_BACKUP = ROOT / "app/src/main/java/com/omarea/filter/SettingsBackup.kt"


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


# ---------------------------------------------------------------- 1. strings.xml
def patch_strings(text: str):
    if 'name="backup_all_settings"' in text:
        return None
    m = re.search(r'^([ \t]*)<string name="sample_export">[^<]*</string>[ \t]*\n', text, re.M) \
        or re.search(r'^([ \t]*)<string name="smaple_clear">[^<]*</string>[ \t]*\n', text, re.M)
    if not m:
        raise PatchError("strings.xml:找不到 sample_export / smaple_clear")
    ind = m.group(1)
    add = (f'{ind}<string name="backup_all_settings">备份所有设置</string>\n'
           f'{ind}<string name="restore_all_settings">恢复所有设置</string>\n')
    return text[:m.end()] + add + text[m.end():]


# ---------------------------------------------------------------- 2. layout
def patch_layout(text: str):
    if "btn_backup_all" in text:
        return None
    idx = unique_index(text, 'android:id="@+id/smaple_clear"', "layout")
    b_start = text.rfind("<Button", 0, idx)
    b_end = text.find("/>", idx)
    if b_start < 0 or b_end < 0:
        raise PatchError("layout:没能识别出'清空自定义'按钮的范围")
    b_line_start = text.rfind("\n", 0, b_start) + 1
    block = text[b_line_start:b_end + 2]
    if "@string/smaple_clear" not in block or 'style="@style/SceneButton"' not in block:
        raise PatchError("layout:'清空自定义'按钮的属性和预期不一致")

    btn_backup = (block.replace("@+id/smaple_clear", "@+id/btn_backup_all")
                       .replace("@string/smaple_clear", "@string/backup_all_settings"))
    btn_restore = (block.replace("@+id/smaple_clear", "@+id/btn_restore_all")
                        .replace("@string/smaple_clear", "@string/restore_all_settings")
                        .replace('android:layout_marginStart="16dp"', 'android:layout_marginStart="8dp"'))

    # '清空自定义'所在的那一行 LinearLayout
    ll_start = text.rfind("<LinearLayout", 0, b_start)
    tag_end = text.find(">", ll_start)
    row_close = text.find("</LinearLayout>", b_end)
    if ll_start < 0 or tag_end < 0 or row_close < 0 or "<LinearLayout" in text[ll_start + 1:row_close]:
        raise PatchError("layout:'清空自定义'所在的行结构和预期不一致")
    row_end = row_close + len("</LinearLayout>")
    row_line_start = text.rfind("\n", 0, ll_start) + 1
    row_indent = text[row_line_start:ll_start]
    if row_indent.strip():
        raise PatchError("layout:LinearLayout 标签不在行首,无法安全插入")

    # 原来'清空自定义'这一行带着底部留白(给右下角的 + 悬浮按钮让位),现在移到最后一行
    start_tag = text[ll_start:tag_end + 1]
    new_start_tag = re.sub(r'\s*android:layout_marginBottom="60dp"', "", start_tag)

    i2 = row_indent + "    "
    new_row = (f'\n\n{row_indent}<LinearLayout\n'
               f'{i2}android:layout_width="match_parent"\n'
               f'{i2}android:layout_height="wrap_content"\n'
               f'{i2}android:layout_marginBottom="60dp"\n'
               f'{i2}android:orientation="horizontal"\n'
               f'{i2}android:paddingLeft="5dp"\n'
               f'{i2}android:paddingRight="5dp">\n\n'
               f'{btn_backup}\n\n'
               f'{btn_restore}\n'
               f'{row_indent}</LinearLayout>')
    return text[:ll_start] + new_start_tag + text[tag_end + 1:row_end] + new_row + text[row_end:]


# ---------------------------------------------------------------- 3. SettingsBackup.kt
SETTINGS_BACKUP_KT = r"""package com.omarea.filter

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * 备份 / 恢复"所有设置":
 *   - SpfConfig.FILTER_SPF 里的全部配置项(开关、亮度微调等,按类型保存)
 *   - 样本数据(包括自定义样本、屏幕最低亮度、滤镜颜色)
 * 全部放在同一个 JSON 文件里。
 */
object SettingsBackup {
    private const val FORMAT_VERSION = 1

    /** 解析并校验后的备份内容 */
    class Parsed(val preferences: Map<String, Any>, val sampleJson: String?)

    /** 导出:返回要写入文件的 JSON 文本 */
    fun export(config: SharedPreferences, sampleData: SampleData): String {
        val prefs = JSONObject()
        for ((key, value) in config.all) {
            val item: JSONObject? = when (value) {
                is Boolean -> JSONObject().put("t", "b").put("v", value)
                is Int -> JSONObject().put("t", "i").put("v", value)
                // Long / Float 用字符串保存,避免精度丢失(例如 19.9f 变成 19.899999618530273)
                is Long -> JSONObject().put("t", "l").put("v", value.toString())
                is Float -> JSONObject().put("t", "f").put("v", value.toString())
                is String -> JSONObject().put("t", "s").put("v", value)
                is Set<*> -> JSONObject().put("t", "set").put("v", JSONArray(value.map { it.toString() }))
                else -> null
            }
            if (item != null) {
                prefs.put(key, item)
            }
        }

        val root = JSONObject()
        root.put("app", "ScreenFilter")
        root.put("type", "all-settings")
        root.put("version", FORMAT_VERSION)
        root.put("preferences", prefs)
        root.put("sampleData", JSONObject(sampleData.exportJson()))
        return root.toString(2)
    }

    /** 解析并校验备份文本,不会修改任何数据;格式不对时抛出异常 */
    fun parse(jsonStr: String): Parsed {
        val root = JSONObject(jsonStr)
        val prefsJson = root.optJSONObject("preferences")
                ?: throw IllegalArgumentException("文件里没有 preferences 字段,可能不是\"所有设置\"备份文件")

        val result = LinkedHashMap<String, Any>()
        for (key in prefsJson.keys()) {
            val item = prefsJson.getJSONObject(key)
            val type = item.getString("t")
            val value: Any = when (type) {
                "b" -> item.getBoolean("v")
                "i" -> item.getInt("v")
                "l" -> item.getString("v").toLongOrNull()
                        ?: throw IllegalArgumentException("设置项 $key 的数值无效")
                "f" -> item.getString("v").toFloatOrNull()
                        ?: throw IllegalArgumentException("设置项 $key 的数值无效")
                "s" -> item.getString("v")
                "set" -> {
                    val array = item.getJSONArray("v")
                    val set = LinkedHashSet<String>()
                    for (i in 0 until array.length()) {
                        set.add(array.getString(i))
                    }
                    set
                }
                else -> throw IllegalArgumentException("设置项 $key 的类型无法识别:$type")
            }
            result[key] = value
        }
        return Parsed(result, root.optJSONObject("sampleData")?.toString())
    }

    /** 校验备份文件,返回(设置项数量, 样本点数量);无效时抛出异常 */
    fun check(jsonStr: String, sampleData: SampleData): Pair<Int, Int> {
        val parsed = parse(jsonStr)
        val sampleCount = parsed.sampleJson?.let { sampleData.checkImportJson(it) } ?: 0
        return Pair(parsed.preferences.size, sampleCount)
    }

    /** 恢复:先全部校验通过,再一次性写入;校验失败时不会改动任何数据 */
    fun restore(jsonStr: String, config: SharedPreferences, sampleData: SampleData, context: Context) {
        val parsed = parse(jsonStr)
        parsed.sampleJson?.let { sampleData.checkImportJson(it) }

        val editor = config.edit()
        editor.clear()
        for ((key, value) in parsed.preferences) {
            when (value) {
                is Boolean -> editor.putBoolean(key, value)
                is Int -> editor.putInt(key, value)
                is Long -> editor.putLong(key, value)
                is Float -> editor.putFloat(key, value)
                is String -> editor.putString(key, value)
                is Set<*> -> editor.putStringSet(key, value.map { it.toString() }.toSet())
            }
        }
        if (!editor.commit()) {
            throw IllegalStateException("写入设置失败")
        }

        parsed.sampleJson?.let {
            sampleData.importJson(it)
            sampleData.saveConfig(context)
        }
    }
}
"""


# ---------------------------------------------------------------- 4. SampleEditActivity.kt
ACT_LISTENERS = r'''
        // 备份 / 恢复所有设置
        btn_backup_all.setOnClickListener { startBackupExport() }
        btn_restore_all.setOnClickListener { startBackupImport() }
'''

ACT_RESULT_BRANCHES = r'''            requestBackupExport -> exportBackupTo(uri)
            requestBackupImport -> importBackupFrom(uri)
'''

ACT_METHODS = r'''    // ---------------- 备份 / 恢复所有设置(全部配置项 + 样本数据,一个 JSON 文件) ----------------
    private val requestBackupExport = 7103
    private val requestBackupImport = 7104

    private fun startBackupExport() {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "application/json"
        intent.putExtra(Intent.EXTRA_TITLE, "screenfilter_backup_$stamp.json")
        startActivityForResult(intent, requestBackupExport)
    }

    private fun startBackupImport() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "*/*"
        intent.putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        startActivityForResult(intent, requestBackupImport)
    }

    private fun readUriText(uri: Uri): String {
        val input = contentResolver.openInputStream(uri)
                ?: throw IllegalStateException("无法读取所选文件")
        return input.use { it.readBytes().toString(Charsets.UTF_8) }.trimStart('\uFEFF')
    }

    private fun exportBackupTo(uri: Uri) {
        try {
            val text = SettingsBackup.export(config, GlobalStatus.sampleData!!)
            val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("无法写入所选文件")
            output.use { it.write(text.toByteArray(Charsets.UTF_8)) }
            Toast.makeText(this, "所有设置已备份", Toast.LENGTH_SHORT).show()
        } catch (ex: Exception) {
            Toast.makeText(this, "备份失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

    private fun importBackupFrom(uri: Uri) {
        val text: String = try {
            readUriText(uri)
        } catch (ex: Exception) {
            Toast.makeText(this, "恢复失败:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }
        val counts: Pair<Int, Int> = try {
            SettingsBackup.check(text, GlobalStatus.sampleData!!)
        } catch (ex: Exception) {
            Toast.makeText(this, "文件格式不正确:" + ex.message, Toast.LENGTH_LONG).show()
            return
        }

        DialogHelper.confirm(this, getString(R.string.restore_all_settings), "文件中有 ${counts.first} 项设置和 ${counts.second} 个样本点。恢复会替换当前的全部设置和样本数据(包括自定义),建议先备份。是否继续?", {
            restoreBackup(text)
        })
    }

    private fun restoreBackup(text: String) {
        try {
            val oldAlignStart = config.getBoolean(SpfConfig.FILTER_ALIGN_START, SpfConfig.FILTER_ALIGN_START_DEFAULT)
            val oldTexture = config.getInt(SpfConfig.TEXTURE, SpfConfig.TEXTURE_DEFAULT)

            SettingsBackup.restore(text, config, GlobalStatus.sampleData!!, applicationContext)

            hasChange = false
            updateChart()
            setViewBackground(filter_color, GlobalStatus.sampleData!!.getFilterColor())

            // 和手动切换这两个开关时做的事保持一致
            if (config.getInt(SpfConfig.TEXTURE, SpfConfig.TEXTURE_DEFAULT) != oldTexture) {
                GlobalStatus.filterUpdateTexture?.run()
            }
            if (config.getBoolean(SpfConfig.FILTER_ALIGN_START, SpfConfig.FILTER_ALIGN_START_DEFAULT) != oldAlignStart) {
                restartFilter()
            }

            // 主界面等页面的开关状态是打开时读取的,关闭应用后重新打开才会显示最新设置
            androidx.appcompat.app.AlertDialog.Builder(this)
                    .setTitle(R.string.restore_all_settings)
                    .setMessage("恢复完成。为了让所有页面显示最新的设置,应用将关闭,请重新打开。")
                    .setCancelable(false)
                    .setPositiveButton(android.R.string.ok) { _, _ -> finishAffinity() }
                    .show()
        } catch (ex: Exception) {
            Toast.makeText(this, "恢复失败:" + ex.message, Toast.LENGTH_LONG).show()
        }
    }

'''


def patch_activity(text: str):
    if "startBackupExport" in text:
        return None
    text = insert_after(text, "        btn_sample_import.setOnClickListener { startSampleImport() }\n",
                        ACT_LISTENERS, "Activity listeners(请先运行 apply_sample_io.py)")
    text = insert_after(text, "            requestSampleImport -> importSamplesFrom(uri)\n",
                        ACT_RESULT_BRANCHES, "Activity onActivityResult(请先运行 apply_sample_io.py)")
    text = insert_before(text, "    private fun restartFilter() {\n", ACT_METHODS, "Activity methods")
    return text


def main():
    if not (ROOT / "settings.gradle").exists():
        print("请在仓库根目录(有 settings.gradle 的那一层)运行这个脚本。")
        return 1

    results = []   # (path, new_text, crlf, label)
    skipped = []
    try:
        for path, fn, label in [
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

        # 新文件 SettingsBackup.kt:不存在或内容不同才写
        if F_BACKUP.exists():
            old, crlf = read(F_BACKUP)
            if old != SETTINGS_BACKUP_KT:
                results.append((F_BACKUP, SETTINGS_BACKUP_KT, crlf, "SettingsBackup.kt"))
            else:
                skipped.append("SettingsBackup.kt")
        else:
            results.append((F_BACKUP, SETTINGS_BACKUP_KT, False, "SettingsBackup.kt"))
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
        data = new.replace("\n", "\r\n") if crlf else new
        path.write_bytes(data.encode("utf-8"))

    print("\n完成。接下来:")
    print("  git diff                      # 看看改了什么")
    print("  git add -A && git commit -m '增加备份/恢复所有设置' && git push")
    print("  然后到 GitHub 的 Actions 页面看编译结果。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
