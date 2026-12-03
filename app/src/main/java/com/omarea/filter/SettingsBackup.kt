package com.omarea.filter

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
