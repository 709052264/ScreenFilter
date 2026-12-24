#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
让屏幕滤镜应用控制 Android 自带的"极暗"(设置 → 无障碍 → 极暗,Extra dim),代替黑色蒙层。

为什么:黑色蒙层是一个覆盖在屏幕上的窗口,旋转屏幕时系统要等它重新画好才显示,这段时间蒙层消失,
屏幕就会亮一下;而且蒙层在极低亮度下会让暗色渐变出现色带。极暗是系统在显示输出时直接压暗,没有窗口。

效果:主页面多一张"用系统极暗代替滤镜蒙层(实验)"卡片:
  - 开关:开启后,滤镜窗口变成透明(只继续负责设置硬件亮度),原来蒙层要提供的暗度交给系统极暗。
    极暗强度 = 滤镜浓度 × 强度系数;关闭滤镜或关闭开关时,恢复极暗原来的设置。
  - 极暗强度系数(25% ~ 200%):整体调整极暗的强度。
  - 反转极暗强度方向:如果发现光照越低屏幕反而越亮,就打开它。
  - 需要用电脑授权一次:
        adb shell pm grant com.omarea.filter android.permission.WRITE_SECURE_SETTINGS
  没授权时开关不会生效,仍然用蒙层。
注意:开启后应用会接管极暗的开关和强度,你在系统里手动改极暗会被覆盖。
这是实验功能:我没有在真机上验证过系统极暗的强度范围和方向,请先用强度系数和反转开关调到合适。

用法(在仓库根目录运行,也可以把仓库路径作为参数):
    python3 apply_extra_dim_backend.py

会新增 1 个文件、修改 5 个文件:
    新增  app/src/main/java/com/omarea/filter/ExtraDim.kt
    修改  app/src/main/java/com/omarea/filter/FilterView.kt          蒙层透明、暗度交给极暗
    修改  app/src/main/java/com/omarea/filter/FilterViewManager.kt   关闭滤镜时恢复极暗
    修改  app/src/main/java/com/omarea/filter/MainActivity.kt        新卡片的逻辑
    修改  app/src/main/res/layout/content_main.xml                    新卡片
    修改  app/src/main/AndroidManifest.xml                            声明 WRITE_SECURE_SETTINGS
"""
import os
import sys

EXTRA_DIM_KT = r'''package com.omarea.filter

import android.content.Context
import android.content.pm.PackageManager
import android.provider.Settings

/**
 * 用系统的"极暗"(设置 → 无障碍 → 极暗,Extra dim)代替滤镜的黑色蒙层。
 *
 * 开启后,滤镜窗口本身变成透明(只继续负责设置硬件亮度),原来蒙层要提供的暗度改由系统极暗提供:
 * 极暗强度 = 滤镜浓度(0~100%) × 强度系数。关闭滤镜或关闭这个选项时,会恢复极暗原来的设置。
 *
 * 需要用电脑授权一次(只用 adb,应用自己无法授予):
 *   adb shell pm grant com.omarea.filter android.permission.WRITE_SECURE_SETTINGS
 */
object ExtraDim {
    const val KEY_ENABLED = "EXTRA_DIM_ENABLED"

    // 强度系数(百分比),整体调整极暗的强度
    const val KEY_SCALE = "EXTRA_DIM_SCALE"
    const val DEFAULT_SCALE = 100

    // 反转强度方向(如果系统里"数值越大越亮",就打开这个)
    const val KEY_INVERT = "EXTRA_DIM_INVERT"

    private const val SETTING_ACTIVATED = "reduce_bright_colors_activated"
    private const val SETTING_LEVEL = "reduce_bright_colors_level"
    private const val PERMISSION = "android.permission.WRITE_SECURE_SETTINGS"

    // 开始接管之前系统里极暗的状态,结束时恢复
    private var savedActivated = 0
    private var savedLevel = 0
    private var active = false

    // 最近一次写入系统的值,没变化就不重复写
    private var lastActivated = -1
    private var lastLevel = -1

    // 权限检查有一点开销,缓存几秒
    private var permissionCheckedAt = 0L
    private var permissionGranted = false

    fun hasPermission(context: Context): Boolean {
        return context.packageManager.checkPermission(PERMISSION, context.packageName) == PackageManager.PERMISSION_GRANTED
    }

    /**
     * 是否使用系统极暗代替蒙层:选项开着,并且已经授权
     */
    fun isEnabled(context: Context): Boolean {
        val config = context.getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)
        if (!config.getBoolean(KEY_ENABLED, false)) {
            return false
        }
        val now = System.currentTimeMillis()
        if (now - permissionCheckedAt > 3000) {
            permissionGranted = hasPermission(context)
            permissionCheckedAt = now
        }
        return permissionGranted
    }

    /**
     * density:原来蒙层要用的滤镜浓度(0~1000)
     */
    fun apply(context: Context, density: Int) {
        val config = context.getSharedPreferences(SpfConfig.FILTER_SPF, Context.MODE_PRIVATE)
        val scale = config.getInt(KEY_SCALE, DEFAULT_SCALE)
        val invert = config.getBoolean(KEY_INVERT, false)
        try {
            val resolver = context.contentResolver
            if (!active) {
                savedActivated = Settings.Secure.getInt(resolver, SETTING_ACTIVATED, 0)
                savedLevel = Settings.Secure.getInt(resolver, SETTING_LEVEL, 0)
                active = true
                lastActivated = -1
                lastLevel = -1
            }
            val strength = Math.round(density / 10.0 * scale / 100.0).toInt().coerceIn(0, 100)
            val activated = if (strength > 0) 1 else 0
            val level = if (invert) 100 - strength else strength
            if (activated == 1 && level != lastLevel) {
                Settings.Secure.putInt(resolver, SETTING_LEVEL, level)
                lastLevel = level
            }
            if (activated != lastActivated) {
                Settings.Secure.putInt(resolver, SETTING_ACTIVATED, activated)
                lastActivated = activated
            }
        } catch (ex: Exception) {
        }
    }

    /**
     * 恢复极暗原来的设置(关闭滤镜、或者关闭这个选项时)
     */
    fun restore(context: Context) {
        if (!active) {
            return
        }
        active = false
        lastActivated = -1
        lastLevel = -1
        try {
            val resolver = context.contentResolver
            Settings.Secure.putInt(resolver, SETTING_LEVEL, savedLevel)
            Settings.Secure.putInt(resolver, SETTING_ACTIVATED, savedActivated)
        } catch (ex: Exception) {
        }
    }
}
'''

CARD = r'''        <!-- 用系统"极暗"代替滤镜蒙层(实验) -->
        <LinearLayout
            android:id="@+id/extra_dim_card"
            android:layout_width="match_parent"
            android:layout_height="wrap_content"
            android:layout_marginTop="4dp"
            android:background="@drawable/card_bg"
            android:orientation="vertical"
            android:padding="20dp">

            <Switch
                android:id="@+id/extra_dim_enable"
                style="@style/option_title"
                android:text="用系统极暗代替滤镜蒙层(实验)" />

            <TextView
                android:id="@+id/extra_dim_status"
                style="@style/option_desc"
                android:text="" />

            <TextView
                style="@style/option_title"
                android:layout_marginTop="12dp"
                android:text="极暗强度系数" />

            <RelativeLayout
                android:layout_width="match_parent"
                android:layout_height="wrap_content"
                android:orientation="horizontal">

                <SeekBar
                    android:id="@+id/extra_dim_scale"
                    android:layout_width="match_parent"
                    android:layout_height="wrap_content"
                    android:max="35"
                    android:progress="15" />

                <TextView
                    android:id="@+id/extra_dim_scale_text"
                    android:layout_width="wrap_content"
                    android:layout_height="wrap_content"
                    android:layout_centerInParent="true"
                    android:text="100%"
                    android:textSize="12dp" />
            </RelativeLayout>

            <Switch
                android:id="@+id/extra_dim_invert"
                style="@style/option_title"
                android:layout_marginTop="12dp"
                android:text="反转极暗强度方向" />

            <TextView
                style="@style/option_desc"
                android:layout_marginTop="4dp"
                android:text="开启后,滤镜窗口变成透明(只负责设置硬件亮度),原来黑色蒙层要提供的暗度交给系统的极暗(设置 → 无障碍 → 极暗),所以不会因为旋转屏幕出现蒙层消失的闪亮。极暗强度 = 滤镜浓度 × 强度系数;如果发现光照越低屏幕反而越亮,就打开「反转极暗强度方向」。需要用电脑授权一次:adb shell pm grant com.omarea.filter android.permission.WRITE_SECURE_SETTINGS 。关闭滤镜或关闭此选项时,会恢复极暗原来的设置。" />
        </LinearLayout>

'''

MAIN_BLOCK = r'''
        // 用系统"极暗"代替滤镜蒙层(实验)
        fun refreshExtraDimStatus() {
            extra_dim_status.text = if (ExtraDim.hasPermission(this)) {
                "状态:已授权。开启后,滤镜需要的暗度由系统极暗提供"
            } else {
                "状态:未授权,开启前请先授权(见下方说明)"
            }
        }
        extra_dim_enable.isChecked = config.getBoolean(ExtraDim.KEY_ENABLED, false)
        extra_dim_invert.isChecked = config.getBoolean(ExtraDim.KEY_INVERT, false)
        refreshExtraDimStatus()
        extra_dim_scale.progress = (config.getInt(ExtraDim.KEY_SCALE, ExtraDim.DEFAULT_SCALE) - 25) / 5
        extra_dim_scale_text.text = (25 + extra_dim_scale.progress * 5).toString() + "%"
        extra_dim_enable.setOnCheckedChangeListener { _, isChecked ->
            config.edit().putBoolean(ExtraDim.KEY_ENABLED, isChecked).apply()
            refreshExtraDimStatus()
            GlobalStatus.filterRefresh?.run()
        }
        extra_dim_invert.setOnCheckedChangeListener { _, isChecked ->
            config.edit().putBoolean(ExtraDim.KEY_INVERT, isChecked).apply()
            GlobalStatus.filterRefresh?.run()
        }
        extra_dim_scale.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                extra_dim_scale_text.text = (25 + progress * 5).toString() + "%"
            }

            override fun onStartTrackingTouch(seekBar: SeekBar?) {
            }

            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                config.edit().putInt(ExtraDim.KEY_SCALE, 25 + seekBar!!.progress * 5).apply()
                GlobalStatus.filterRefresh?.run()
            }
        })
'''

VIEW_OLD = '''        if (this.currentAlpha != (effectiveValue / 4.2).toInt()) {
            this.currentAlpha = (effectiveValue / 4.2).toInt()
            invalidate()
        }
'''
VIEW_NEW = '''        // 用系统极暗代替蒙层时,蒙层本身透明,暗度交给系统极暗
        val dimWithSystem = ExtraDim.isEnabled(context)
        if (dimWithSystem) {
            ExtraDim.apply(context, effectiveValue)
        } else {
            ExtraDim.restore(context)
        }
        val value = if (dimWithSystem) 0 else (effectiveValue / 4.2).toInt()
        if (this.currentAlpha != value) {
            this.currentAlpha = value
            invalidate()
        }
'''

CLOSE_OLD = '''            Settings.System.putInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS, v)
        } catch (ex: Exception) {
        }
        resetState()
'''
CLOSE_NEW = CLOSE_OLD + '''        ExtraDim.restore(context)
'''

ACT_ANCHOR = '''        })
        brightness_offset.progress = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) + (brightness_offset.max / 2)
'''
ACT_NEW = '''        })
''' + '@@PLACEHOLDER@@' + '''        brightness_offset.progress = config.getInt(SpfConfig.BRIGTHNESS_OFFSET, SpfConfig.BRIGTHNESS_OFFSET_DEFAULT) + (brightness_offset.max / 2)
'''

MANIFEST_ANCHOR = '''    <uses-permission
        android:name="android.permission.WRITE_SETTINGS"
        tools:ignore="ProtectedPermissions" />
'''
MANIFEST_NEW = MANIFEST_ANCHOR + '''    <uses-permission
        android:name="android.permission.WRITE_SECURE_SETTINGS"
        tools:ignore="ProtectedPermissions" />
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


def write(path, text, crlf=False):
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
    java = 'app/src/main/java/com/omarea/filter/'
    view_path = find_file(root, 'FilterView.kt', java)
    manager_path = find_file(root, 'FilterViewManager.kt', java)
    activity_path = find_file(root, 'MainActivity.kt', java)
    layout_path = find_file(root, 'content_main.xml', 'app/src/main/res/layout/')
    manifest_path = find_file(root, 'AndroidManifest.xml', 'app/src/main/')
    kt_path = os.path.join(os.path.dirname(view_path), 'ExtraDim.kt')
    if os.path.exists(kt_path):
        sys.exit('已经改过了(ExtraDim.kt 已存在),没有再次修改。')

    view, view_crlf = read(view_path)
    manager, manager_crlf = read(manager_path)
    activity, activity_crlf = read(activity_path)
    layout, layout_crlf = read(layout_path)
    manifest, manifest_crlf = read(manifest_path)

    view = replace_once(view, VIEW_OLD, VIEW_NEW, 'FilterView.kt: setAlpha')
    manager = replace_once(manager, CLOSE_OLD, CLOSE_NEW, 'FilterViewManager.kt: close')
    activity = replace_once(activity, ACT_ANCHOR, ACT_NEW.replace('@@PLACEHOLDER@@', MAIN_BLOCK.lstrip('\n')), 'MainActivity.kt: brightness_offset 初始化')
    manifest = replace_once(manifest, MANIFEST_ANCHOR, MANIFEST_NEW, 'AndroidManifest.xml: WRITE_SETTINGS')

    # 新卡片放在"亮度控制器"卡片之前
    marker = 'android:id="@+id/brightness_controller"'
    if layout.count(marker) != 1:
        sys.exit('content_main.xml:找不到亮度控制器卡片(找到 %d 处),没有修改任何文件。' % layout.count(marker))
    switch_index = layout.index(marker)
    card_start = layout.rfind('<LinearLayout', 0, switch_index)
    line_start = layout.rfind('\n', 0, card_start) + 1
    layout = layout[:line_start] + CARD + layout[line_start:]

    write(kt_path, EXTRA_DIM_KT)
    write(view_path, view, view_crlf)
    write(manager_path, manager, manager_crlf)
    write(activity_path, activity, activity_crlf)
    write(layout_path, layout, layout_crlf)
    write(manifest_path, manifest, manifest_crlf)
    print('已新增:')
    print('  ' + kt_path)
    print('已修改:')
    for p in (view_path, manager_path, activity_path, layout_path, manifest_path):
        print('  ' + p)


if __name__ == '__main__':
    main()
