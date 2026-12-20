#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修复"添加样本数据":点加号打开对话框时,初始的屏幕亮度和样本曲线对不上。

现象:打开时 4 lux 显示的屏幕亮度是 1.2%,拖动环境光照滑块再回到 4 lux 才显示正确的 3.6%。

原因:对话框打开后,第一次读到传感器光照时,先按样本曲线把亮度设成 3.6%(和拖动滑块时一样),
紧接着又用 DynamicOptimize.optimizedBrightness 算出的"实际生效亮度"覆盖了它。
这个值已经包含了亮度微调、夜间模式等调整,所以和样本曲线不一样。

修复:初始亮度和拖动环境光照滑块时保持一致,直接取样本曲线在这个光照下的亮度,并同步滤镜预览。

用法(在仓库根目录运行,也可以把仓库路径作为参数):
    python3 fix_sample_initial_brightness.py
"""
import os
import sys

OLD = '''                        filterUpdateByLux(lux)?.run {
                            sampleBrightness.progress = this
                            sampleBrightnessText.text = (this / 10.0).toString()
'''

NEW = '''                        // 初始亮度和拖动环境光照滑块时保持一致:取样本曲线在这个光照下的亮度
                        // (不含亮度微调、夜间模式,否则会和样本曲线对不上)
                        GlobalStatus.sampleData!!.getVitualSample(sampleLuxView.progress)?.run {
                            sampleBrightness.progress = this
                            sampleBrightnessText.text = (this / 10.0).toString()
                            filterUpdate(this)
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
        sys.exit('找不到唯一的 %s(找到 %d 个)。请在仓库根目录运行,或把仓库路径作为参数。' % (name, len(hits)))
    return hits[0]


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    path = find_file(root, 'SampleEditActivity.kt', 'app/src/main/java/com/omarea/filter/')
    with open(path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    crlf = '\r\n' in text
    text = text.replace('\r\n', '\n')

    if 'getVitualSample(sampleLuxView.progress)?.run' in text:
        sys.exit('已经改过了,没有再次修改。')
    n = text.count(OLD)
    if n != 1:
        sys.exit('SampleEditActivity.kt:找到 %d 处传感器初始化代码(应为 1 处),代码和预期不一样,没有修改。' % n)
    text = text.replace(OLD, NEW, 1)

    if crlf:
        text = text.replace('\n', '\r\n')
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)
    print('已修改:' + path)


if __name__ == '__main__':
    main()
