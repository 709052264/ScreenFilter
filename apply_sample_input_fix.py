#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
"添加样本数据"界面:右侧的两个数字(环境光照 lux、屏幕亮度 %)可以直接点开输入。

用法(在仓库根目录运行,也可以把仓库路径作为参数):
    python3 apply_sample_input_fix.py
    python3 apply_sample_input_fix.py /path/to/ScreenFilter

会修改两个文件:
    app/src/main/res/layout/sample_edit.xml                    两个数字从 TextView 改成 EditText
    app/src/main/java/com/omarea/filter/SampleEditActivity.kt  输入后让滑块和滤镜同步

使用方式:
    点右侧的数字 -> 弹出数字键盘 -> 输入 -> 点键盘的"完成"(或点滑块 / 加减按钮 / 另一个输入框 / 保存)即生效。
    环境光照:整数(单位 lux),超过滑块最大值时自动扩大滑块范围。
    屏幕亮度:百分比,可以带一位小数(0.1 ~ 100),输入后滤镜会立即按这个亮度显示。
    先输入环境光照、再输入屏幕亮度:改环境光照时,屏幕亮度会按样本曲线自动跟着变(和拖动滑块时一样)。
    输入无效(空、超出范围)时会恢复成原来的数字。
"""
import os
import sys

# ---------------- 布局:两个 TextView -> EditText ----------------
LUX_OLD = '''        <TextView
            android:layout_width="50dp"
            android:textAlignment="textEnd"
            android:id="@+id/sample_lux_text"
            android:layout_height="wrap_content"
            android:text="0lux" />
'''

LUX_NEW = '''        <EditText
            android:id="@+id/sample_lux_text"
            android:layout_width="64dp"
            android:layout_height="wrap_content"
            android:minHeight="0dp"
            android:paddingTop="4dp"
            android:paddingBottom="4dp"
            android:textAlignment="textEnd"
            android:textSize="14sp"
            android:inputType="number"
            android:imeOptions="actionDone"
            android:maxLength="6"
            android:maxLines="1"
            android:selectAllOnFocus="true"
            android:text="0" />
'''

BRIGHTNESS_OLD = '''        <TextView
            android:id="@+id/sample_brightness_text"
            android:layout_width="50dp"
            android:textAlignment="textEnd"
            android:layout_height="wrap_content" />
'''

BRIGHTNESS_NEW = '''        <EditText
            android:id="@+id/sample_brightness_text"
            android:layout_width="64dp"
            android:layout_height="wrap_content"
            android:minHeight="0dp"
            android:paddingTop="4dp"
            android:paddingBottom="4dp"
            android:textAlignment="textEnd"
            android:textSize="14sp"
            android:inputType="numberDecimal"
            android:imeOptions="actionDone"
            android:maxLength="5"
            android:maxLines="1"
            android:selectAllOnFocus="true" />
'''

# ---------------- Kotlin ----------------
# 1) 输入框的提交逻辑(放在 var currentLux 之后)
INPUT_BLOCK = '''
        // ---- 数字输入:点右侧的数字可以直接输入,点键盘的"完成"或点其它控件后生效 ----
        var inputFinished = false
        val inputMethodManager = getSystemService(Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager

        // 环境光照:整数 lux
        fun commitLuxInput() {
            if (inputFinished) {
                return
            }
            val value = sampleLuxValueView.text.toString().trim().toDoubleOrNull()?.let { Math.round(it).toInt() }
            if (value != null && value >= 0 && value != sampleLuxView.progress) {
                if (value > sampleLuxView.max) {
                    sampleLuxView.max = value
                }
                // 和拖动滑块一样,屏幕亮度会按样本曲线跟着变
                sampleLuxView.progress = value
            }
            // 输入无效时恢复显示
            sampleLuxValueView.text = sampleLuxView.progress.toString()
        }

        // 屏幕亮度:百分比,最多一位小数(滑块的单位是 0.1%)
        fun commitBrightnessInput() {
            if (inputFinished) {
                return
            }
            val percent = sampleBrightnessText.text.toString().trim().replace(',', '.').toDoubleOrNull()
            if (percent != null) {
                var value = Math.round(percent * 10).toInt()
                if (value < 1) {
                    value = 1
                }
                if (value > sampleBrightness.max) {
                    value = sampleBrightness.max
                }
                if (value != sampleBrightness.progress) {
                    sampleBrightness.progress = value
                }
            }
            sampleBrightnessText.text = (sampleBrightness.progress / 10.0).toString()
        }

        sampleLuxValueView.setOnFocusChangeListener { _, hasFocus ->
            if (!hasFocus) {
                commitLuxInput()
            }
        }
        sampleBrightnessText.setOnFocusChangeListener { _, hasFocus ->
            if (!hasFocus) {
                commitBrightnessInput()
            }
        }
        val onInputDone = android.widget.TextView.OnEditorActionListener { _, actionId, _ ->
            if (actionId == android.view.inputmethod.EditorInfo.IME_ACTION_DONE) {
                commitLuxInput()
                commitBrightnessInput()
                // 让输入框失去焦点并收起键盘
                dialogView.requestFocus()
                inputMethodManager.hideSoftInputFromWindow(dialogView.windowToken, 0)
                true
            } else {
                false
            }
        }
        sampleLuxValueView.setOnEditorActionListener(onInputDone)
        sampleBrightnessText.setOnEditorActionListener(onInputDone)
'''

# 2) 对话框创建之后:键盘不自动弹出、弹出时窗口上移,默认焦点放在根视图上
WINDOW_BLOCK = '''
        // 打开对话框时不要自动弹出键盘;弹出键盘时窗口整体上移,避免挡住输入框
        alertDialog!!.dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN or WindowManager.LayoutParams.SOFT_INPUT_ADJUST_PAN)
        dialogView.isFocusableInTouchMode = true
        dialogView.requestFocus()
'''

# 3) 末尾:点滑块 / 加减按钮时先收起键盘并提交已输入的数字
TAIL_BLOCK = '''
        // 点滑块和加减按钮时,先收起键盘并让输入框失去焦点(已输入的数字会先生效)
        val leaveInputOnTouch = View.OnTouchListener { _, event ->
            if (event.action == android.view.MotionEvent.ACTION_DOWN) {
                dialogView.requestFocus()
                inputMethodManager.hideSoftInputFromWindow(dialogView.windowToken, 0)
            }
            false
        }
        listOf(R.id.sample_lux, R.id.sample_brightness, R.id.sample_edit_minus, R.id.sample_edit_plus, R.id.sample_edit_alpha_minus, R.id.sample_edit_alpha_plus).forEach {
            dialogView.findViewById<View>(it).setOnTouchListener(leaveInputOnTouch)
        }
'''

ANCHOR_CURRENT_LUX = '        var currentLux = -1f\n'
ANCHOR_DIALOG = '        alertDialog = DialogHelper.customDialog(this, dialogView).setCancelable(false)\n'
ANCHOR_CANCEL = '            // GlobalStatus.sampleData!!.removeSample(sampleBrightness.progress)\n'
ANCHOR_SAVE = '            GlobalStatus.sampleData!!.replaceSample(sampleLuxView.progress, sampleBrightness.progress)\n'
ANCHOR_DISMISS = '        alertDialog!!.setOnDismissListener {\n            lightSensorManager.stop()\n'
ANCHOR_TAIL = '''        dialogView.findViewById<View>(R.id.sample_edit_alpha_plus).setOnClickListener {
            if (sampleBrightness.progress < sampleLuxView.max) {
                sampleBrightness.progress += 1
            }
        }
    }
}
'''


def find_file(root, name, must_contain):
    hits = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('.git', 'build', 'node_modules', '.gradle')]
        if name in files:
            path = os.path.join(base, name)
            if must_contain in path.replace(os.sep, '/'):
                hits.append(path)
    if len(hits) != 1:
        sys.exit('找不到唯一的 %s(找到 %d 个,路径需包含 %s)。请在仓库根目录运行,或把仓库路径作为参数。' % (name, len(hits), must_contain))
    return hits[0]


def read(path):
    with open(path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    crlf = '\r\n' in text
    return text.replace('\r\n', '\n'), crlf


def write(path, text, crlf):
    if crlf:
        text = text.replace('\n', '\r\n')
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def replace_once(text, old, new, what):
    n = text.count(old)
    if n != 1:
        sys.exit('%s:找到 %d 处(应为 1 处),代码和预期不一样,没有修改任何文件。' % (what, n))
    return text.replace(old, new, 1)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    kt_path = find_file(root, 'SampleEditActivity.kt', 'app/src/main/java/com/omarea/filter/')
    xml_path = find_file(root, 'sample_edit.xml', 'app/src/main/res/layout/')

    kt, kt_crlf = read(kt_path)
    xml, xml_crlf = read(xml_path)

    if 'commitLuxInput' in kt:
        sys.exit('已经改过了(SampleEditActivity.kt 里已有 commitLuxInput),没有再次修改。')

    # 布局
    xml = replace_once(xml, LUX_OLD, LUX_NEW, 'sample_edit.xml 的环境光照数字')
    xml = replace_once(xml, BRIGHTNESS_OLD, BRIGHTNESS_NEW, 'sample_edit.xml 的屏幕亮度数字')

    # Kotlin(全部校验通过后才会写文件)
    kt = replace_once(kt, ANCHOR_CURRENT_LUX, ANCHOR_CURRENT_LUX + INPUT_BLOCK, 'SampleEditActivity.kt: var currentLux')
    kt = replace_once(kt, ANCHOR_DIALOG, ANCHOR_DIALOG + WINDOW_BLOCK, 'SampleEditActivity.kt: customDialog')
    kt = replace_once(kt, ANCHOR_CANCEL, ANCHOR_CANCEL + '            inputFinished = true\n', 'SampleEditActivity.kt: 取消按钮')
    kt = replace_once(kt, ANCHOR_SAVE,
                      '            // 保存前先让已输入但还没生效的数字生效\n'
                      '            commitLuxInput()\n'
                      '            commitBrightnessInput()\n'
                      '            inputFinished = true\n' + ANCHOR_SAVE,
                      'SampleEditActivity.kt: 保存按钮')
    kt = replace_once(kt, ANCHOR_DISMISS,
                      '        alertDialog!!.setOnDismissListener {\n            inputFinished = true\n            lightSensorManager.stop()\n',
                      'SampleEditActivity.kt: 对话框关闭')
    kt = replace_once(kt, ANCHOR_TAIL, ANCHOR_TAIL[:-len('    }\n}\n')] + TAIL_BLOCK + '    }\n}\n', 'SampleEditActivity.kt: 函数结尾')

    write(xml_path, xml, xml_crlf)
    write(kt_path, kt, kt_crlf)
    print('已修改:')
    print('  ' + xml_path)
    print('  ' + kt_path)


if __name__ == '__main__':
    main()
