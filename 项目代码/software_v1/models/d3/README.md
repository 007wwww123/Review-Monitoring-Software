# D3 冻结模型（演示用）

本目录保存 D3 Hollenbeck 账号级风险演示使用的 LightGBM 模型：

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `lightgbm.txt` | 858 KB | `c07610f34a31c38ffd25b343104a3a18a10a33c1f6ae76970242435283e11d26` |

模型信息：

- 466 维 reviewer 特征；
- 242 棵树；
- LightGBM binary 目标，冻结阈值 `0.8204679102935399`；
- 训练来源为 Hollenbeck 验证集开发基线，seed 2026。

## 使用限制

这是**演示模型**，不是正式生产模型，也不替代人工审核。后端通过 `D3_DEMO_DIRECTORY` 读取该文件；要让 D3 演示完整运行，同一目录还需要：

```text
lightgbm.txt
calibration.json
accounts.npz
```

仓库只提交了 `lightgbm.txt`。`calibration.json` 和 `accounts.npz` 仍由部署/研究环境提供，不随常规提交分发；数据集和特征快照不得提交。

## 提交说明

项目默认不提交模型权重。本文件是按演示需要显式纳入仓库的 D3 冻结模型；正式部署仍应通过受控模型目录和 manifest 校验，不应依赖本目录。
