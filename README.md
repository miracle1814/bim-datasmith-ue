# BIM Datasmith UE

**在调整建筑材质时，保留每个可交互构件的身份。**

Audit Datasmith scenes, preserve object IDs during PBR conversion and verify imports in Unreal Engine. Python 3.10+ · Local workflow · v1.1.0

一份网格可以被多个设备复用。假设三台传感器共用一个模型，导入后仍应能分别读到 AX、BY 和 CZ。这个技能在转换前后检查构件信息，并可在独立 UE 工程中再次核对。

~~~mermaid
flowchart LR
  A[Revit Datasmith] --> B[构件与资源检查]
  B --> C[原生 PBR 构建]
  B -.可选.-> D[Twinmotion 调整前后两份导出]
  D -.材质差异.-> C
  C --> E[UE 导入验证]
  E --> F[交付目录]
~~~

## 快速体验

下载仓库并解压，在含 SKILL.md 的目录中运行以下命令。离线测试只需 Python 标准库。

~~~sh
python scripts/pipeline.py demo
python scripts/smoke_test.py
~~~

第一条命令演示三台设备共享一张网格，第二条运行 15 项测试。测试在临时目录里创建虚构 XML 和占位网格，仅检查程序行为。实际导入需要有效的模型资源。

**作为 Agent Skill 使用**时，将含 SKILL.md 的目录命名为 bim-datasmith-ue，放入客户端的技能目录。首次使用可这样提问。

> 请只读检查我的 Datasmith 场景。按 AssetID 核对独立设备，列出未解析的资源，并说明能否生成 UE 原生材质。

**作为命令行工具使用**时，在 [操作指南](SKILL.md) 中查看完整步骤，按 [配置模板](assets/example.json) 替换本机数据。

| 任务 | 入口 | 结果 |
| --- | --- | --- |
| 场景检查 | pipeline.py inspect / validate | Actor、网格、材质与编号统计 |
| 可选材质预览 | pipeline.py prepare | Twinmotion 导入场景和替换表 |
| 原生材质转换 | pipeline.py build | UE PBR 场景及引用资源 |
| 导入验证 | verify_ue.py | 独立测试工程与核验报告 |
| 精简打包 | pipeline.py pack | 标准 UE 目录及可选源模型 |

## 编号核验

给 id.expected 提供独立台账，即使导出后的设备数量和去重数都没变，也能检出被替换的编号。报告中的 verified_ids 只计算匹配目标标签的设备。参见 [排错与验收示例](references/acceptance.md)。

## 适用边界

- 基准输入需为保留独立构件、使用 MaterialInstance 且未嵌入贴图的 Revit Datasmith 导出。不能从已丢失属性的合并模型推回原始编号。
- 纹理生成器可选，需 NumPy 和 Pillow。真实材质库编号、比例和着色效果需按软件版本校准。
- 导入验证器面向 Windows 上的 UE 5 编辑器，已在 UE 5.3.2 测试。运行时交互与性能需要另行验收。
- 所有示例均使用虚构数据。使用者的配置、导出包及核验报告可能含项目资料，请留在自己的工作区。
