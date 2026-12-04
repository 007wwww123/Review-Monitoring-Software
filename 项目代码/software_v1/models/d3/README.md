# D3 冻结演示产物

本目录保存 D3 Hollenbeck 账号级风险演示使用的三个冻结文件：

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `lightgbm.txt` | 858 KB | `c07610f34a31c38ffd25b343104a3a18a10a33c1f6ae76970242435283e11d26` |
| `calibration.json` | 109 KB | `48c6a12cb6e7972031775e0fd2353a4694cd53fcbcc4e9cbe1dc95ccd0f3189a` |
| `accounts.npz` | 8.6 MB | `a79fa756526507187d204bcfb10ee4cb2fd514bbf68ae9b2a0bd8ae4c01af788` |

模型信息：

- 466 维 reviewer 特征；
- 242 棵树；
- LightGBM binary 目标，冻结阈值 `0.8204679102935399`；
- 训练来源为 Hollenbeck 验证集开发基线，seed 2026。

## 完整性校验

上传前已执行以下检查，全部通过：

- `calibration.json` 可解析；`seed=2026`、`scoring_unit=reviewer`、阈值和商品权重符合冻结契约；2,848 个商品系数均为有限数值。
- `accounts.npz` 的 ZIP 成员 CRC 正常；包含 `keys/features/cold/products`；7,353 个账号键唯一且为 64 位 SHA-256；特征形状 `(7353, 466)` 且全部有限；`cold` 为布尔数组；商品列表均为非空字符串列表。
- 用这三个文件重放 D3 验证集指标，精确复现研究记录：AP `0.7033149010015289`、AUC `0.9176018783711091`、Brier `0.07461174277523809`，阈值下 241 TP / 23 FP、264 个待复核账号。

## 使用

将 `D3_DEMO_DIRECTORY` 指向本目录即可启动演示：

```bash
export D3_DEMO_DIRECTORY=/absolute/path/to/software_v1/models/d3
```

## 测试账号 ID

`accounts.npz` 只保存 SHA-256 指纹，无法反推出可填入 `user_id` 的原始 reviewer id。需要从研究特征文件生成测试名单时运行：

```bash
cd 项目代码/software_v1
python scripts/list_d3_demo_accounts.py /path/to/fake-review-detection --fake 5 --honest 5
```

脚本会输出 fake/honest 账号、评论数、D3 分数和是否超过阈值，并自动覆盖以下情况：

- `fake_flagged`：刷评账号且被模型标为待复核；
- `fake_missed`：刷评账号但分数低于阈值；
- `honest_clean`：正常账号且低于阈值；
- `honest_false_positive`：正常账号但被模型标为待复核。

输出包含研究标签，属于研究数据，**不要提交到仓库**；只在本地或私下提供给测试人员。

## 边界

这是**演示模型和验证集派生快照**，不是正式生产模型，也不替代人工审核。

- `accounts.npz` 只含匿名账号键、特征、冷启动标记和商品列表，不含原始评论文本或原始 reviewer id；
- 快照只覆盖 Hollenbeck 验证集 7,353 个账号，快照外账号会返回 422；
- 项目默认不提交模型权重和数据集。这三个文件是按 D3 演示需要显式纳入仓库的冻结产物；正式部署仍应通过受控模型目录和 manifest 校验，不应依赖本目录；
- 演示账号名单脚本所需的 `experiments/precision90/reviewer_features_v2.npz` 已随仓库提供；它含原始 reviewer id 和研究标签，属于研究数据，不得在演示界面、报告或对外材料中原样公开。`public_reviews.zip`、`d2_graph_embeddings.npz` 仍不提交。
