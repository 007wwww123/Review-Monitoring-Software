# Hollenbeck 数据加载器（研究代码副本）

本目录保存 D3 演示所需的 Hollenbeck 数据加载代码副本，来源为研究工作区的：

```text
虚假评论检测系统_最新源码/research/src/
  data.py
  history_features.py
  datasets/hollenbeck.py
  datasets/__init__.py（本仓库仅保留 Hollenbeck 导出）
```

保留原因：`scripts/build_d3_demo_snapshot.py` 需要按 Hollenbeck 原始 CSV 重建 D3 的账号商品列表和商品时间特征。把加载器源码放进仓库便于审计数据契约；**这里没有数据集、模型权重或特征快照**。

## 文件校验

| 文件 | SHA-256 |
| --- | --- |
| `src/data.py` | `00845d5366379ee49cad7e7126bae9fda24bbd786c46b55f4c8a446b69181545` |
| `src/history_features.py` | `3fe02c9ed38158e0b648c88a8b79aa8492fe480dd530e846d06a6c35918ac478` |
| `src/datasets/hollenbeck.py` | `893861e893464b3432a8578ad997b38c2ef5b1109ff6e2565ca752bbf739219e` |

`src/datasets/__init__.py` 为适配本仓库做了裁剪，只导出 Hollenbeck 相关符号，不包含原研究包的 YelpChi 加载器。

## 使用

该包需要研究数据文件 `public_reviews.zip` 或解压后的 CSV，但数据文件不随仓库分发：

```bash
cd 项目代码/software_v1/scripts/research
PYTHONPATH=. python - <<'PY'
from src.datasets import load_hollenbeck_data
data = load_hollenbeck_data("/path/to/public_reviews.zip")
print(data.n, "reviews")
PY
```

D3 演示的完整构建命令见仓库根目录 `README.md` 的「D3 Hollenbeck 账号级演示模式」。
