---
name: bim-datasmith-ue
description: 检查 Revit 导出的 Datasmith 场景，核对构件编号和网格引用，将材质转换为 UE 原生 PBR，可选迁移 Twinmotion 的材质调整并在 Unreal Engine 中验证导入。适用于 BIM、数字孪生、独立设备交互、贴图缩放和精简交付。Use for Datasmith audits, Twinmotion material transfer and UE import validation.
---

# BIM 到 Unreal Engine 交付

先确认用户需要检查、转换、导入验证还是打包。只要求检查时执行只读命令，说明发现的问题即可。以可信的原始导出为准，保留用户原文件和已验收版本。

## 1. 识别输入

从本技能目录运行 Python 3.10+。下文的 work 代表用户指定的独立工作区，实际运行时换成相应路径。输出目录必须是源目录之外尚不存在的目录。只处理可信的本地文件，避免将包含业务属性的模型、配置和日志上传到外部服务。

~~~sh
python scripts/pipeline.py inspect work/source/scene.udatasmith
~~~

- 先核对 Host、材质标签、Actor、网格、贴图引用和编号统计。inspect 和 validate 使用相同的检查逻辑，均可加 --profile。无配置时只统计默认 AssetID 字段，缺少该字段不代表已核对业务编号。
- 保留独立 Actor 的 Revit 场景作为几何与属性基准。多个 Actor 可以共享同一张网格，逐个核实其元数据。遇到合并、缺失或重复编号时，回到可靠的原始导出。不要凭排列猜测丢失的编号。
- 脚本读取 .udatasmith 和配套资源。只有 RVT 或 TM 时，先在相应软件单独导出。转换器支持使用 MaterialInstance 且无嵌入贴图的 Revit 基准，不会直接改写复杂材质图。

## 2. 按本地场景填写配置

复制 [示例配置](assets/example.json) 到 work/profile.json。示例是虚构的三台传感器，须按实际数据修改。

- materials 的键与源材质 label 一致。每个目标 label 使用唯一的英文字母、数字和下划线。color 是六位 sRGB 十六进制值。metallic、roughness 与可选 opacity 的范围是 0 到 1。
- 有业务编号时，设置 id.key 为真实元数据字段，label_regex 匹配完整标签，首个捕获组与编号字符串逐字比对。标签不含编号时用无捕获组的表达式。用独立清单确定 count，保留前导零。无编号需求时移除整个 id。
- uv_unit_m 是模型一个 UV 单位所对应的米数。size_m 是每次纹理重复的米数。用已知长度校准。base_map、normal、rough_map 填写 PNG 文件名，省略扩展名。基础色使用 sRGB，法线与粗糙度使用线性值。贴图接管对应的颜色或粗糙度通道。
- 可选运行下方生成器创建七张示例图，依赖 NumPy 与 Pillow。若使用自有贴图，直接指定其目录。示例地面可填入 T_floor_BC、T_floor_N 和 T_floor_R。

~~~sh
python scripts/pipeline.py validate work/source/scene.udatasmith --profile work/profile.json
python scripts/make_textures.py work/textures
~~~

## 3. 可选的 Twinmotion 调整

需要替换表时，先给每个材质补充 tm 和 guid，分别取自用户本机 Twinmotion 材质库的名称和实际 GUID。示例不内置库编号。名称匹配使用 Contains，避免名称互相包含。对照当前版本模板检查 CSV 列及参数单位。

~~~sh
python scripts/pipeline.py prepare work/source/scene.udatasmith --profile work/profile.json --out work/preview
~~~

导入 preview 里的 Scene_TM.udatasmith，保留层级并启用 Substitution.csv。分别保存调整前和调整后的两份导出。颜色匹配不唯一时，在配置中写入 tm_label 指向确切的导出材质标签。tm_roughness_scale 默认为 1，按库材质校准。

## 4. 构建原生 PBR

~~~sh
python scripts/pipeline.py build work/source/scene.udatasmith --profile work/profile.json --textures work/textures --out work/native
python scripts/pipeline.py validate work/native/Scene_UE.udatasmith --profile work/profile.json
~~~

无贴图时可省略 --textures。迁移材质调整时给 build 同时追加 --tm-reference work/before/scene.udatasmith 和 --tm-edited work/after/scene.udatasmith。只提取可映射的色调、金属度、粗糙度和正向 UV 缩放变化。不要再次把倍率计入 size_m。遇到材质增删、纹理替换、UV 位移或其他不支持的参数时，先核实差异并单独处理。视觉结果需在目标光照下复核。

## 5. 验证与交付

Windows 下使用已安装且可信的 UnrealEditor-Cmd.exe，将以下命令中的路径替换为实际路径。验证器创建独立工程并启用 DatasmithImporter、PythonScriptPlugin 与 EditorScriptingUtilities。验证可能耗时并占用空间，保留报告供本地核对。

~~~sh
python scripts/verify_ue.py work/native/Scene_UE.udatasmith --profile work/profile.json --editor "ENGINE/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" --work work/probe
python scripts/pipeline.py pack work/native/Scene_UE.udatasmith --profile work/profile.json --out work/delivery
python scripts/pipeline.py validate work/delivery/UE/Scene_UE.udatasmith --profile work/profile.json
~~~

有 verified.json 才报告 UE 实测。核对 Actor 数量、材质集合及配置所选对象的编号、标签、位置和已有父级。运行时点击、碰撞、转轴、动画与帧率需要在目标应用中另测。缺少编辑器时明确标注仅完成文件检查。

pack 复制场景及引用的网格和 PNG。仅在用户要求同时交付源模型时传 --rvt 和指定文件。交付目录仍含原始业务元数据，打包流程不会自动脱敏。报告最终入口、测试范围、异常和未验证事项。
