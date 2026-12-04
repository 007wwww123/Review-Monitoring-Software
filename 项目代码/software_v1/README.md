# 基于ALBERT-GRU门控融合的虚假评论检测系统 V1.0

本项目是浏览器/服务器架构的评论审核系统。正式模型固定为ALBERT语义流、GRU行为时序流和自适应向量门控融合层。最终真假只由融合真实性头决定；四维语义匹配度、行为异常二分类和五维行为匹配度只提供辅助证据。

## 已实现能力

- FastAPI、Pydantic、JWT、SQLAlchemy和Alembic后端；
- Vue 3和TypeScript前端；
- MySQL评论、任务、结果、模型、评估、报告及审计数据模型；
- 单条同步检测和数据库队列式批量检测；
- FastAPI进程及GPU Worker各自启动时加载一次完整融合模型；
- 模型manifest、检查点SHA-256、配置SHA-256和固定标签顺序校验；
- 真实测试集Recall、F1、PR-AUC、ROC-AUC和混淆矩阵评估；
- Explanation JSON v2和解释边界声明；
- Docker Compose部署模板。

权重和已填充manifest不在仓库中。当前[模型清单](configs/model_manifest.json)保留`pending_deployment_values`，填写真实版本、路径、哈希和环境记录后才能正式启动模型服务。

## 关键数据流

```mermaid
flowchart LR
    A["评论文本"] --> B["ALBERT语义编码"]
    B --> B1["语义真假辅助头"]
    B --> B2["四维语义匹配度"]
    C["目标时间之前的用户历史"] --> D["BehaviorFeatureBuilder"]
    D --> E["GRU时序编码"]
    E --> E1["行为异常辅助头"]
    E --> E2["五维行为匹配度"]
    B --> F["自适应门控融合"]
    E --> F
    F --> G["融合真假二分类"]
    G --> H["最终结果"]
    B2 --> H
    E2 --> H
```

客户端只能提交原始历史事件，不能提交加工后的十维行为向量。训练、验证和线上推理共同使用`model_core/spam_cascade/data.py`中的`BehaviorFeatureBuilder`。历史查询严格限定在目标评论时间之前。

## D3 Hollenbeck 账号级演示模式

`_download/d3-deployment` 中的 D3 是研究阶段的**账号级**基线：它给每个 reviewer 打一个刷评风险分数，而不是给单条评论判真假。D3 依赖账号的全部评论、商品历史和共评关系图，共 466 维特征。现有单条检测接口最多只收到一条评论和 30 条该账号历史，无法在线重建这些特征，因此演示适配器使用 Hollenbeck 验证集上预先计算并冻结的特征快照。

这一模式与正式 ALBERT-GRU 服务的边界不同：

- **只读取 `user_id`**。请求中的文本、评分、商品和 `behavior_history` 仍会写入检测记录，但不参与 D3 评分；同一账号重复提交会得到相同分数。
- **只覆盖快照内的账号**。`user_id` 必须是 Hollenbeck 验证集中的原始 reviewer id；不在快照内时接口返回 422。
- **解释使用 `explanation.d3`**。结果包含账号风险分数、复核阈值、基础分和商品 log-odds 校正，不生成语义/行为细分类或门控权重。
- **不支持模型评估接口**。D3 的监督单位是账号，不能按评论级 TSV 标签评估。

### 准备演示目录

演示目录需要包含三个文件：

```text
<D3_DEMO_DIRECTORY>/
  lightgbm.txt       # 冻结的 D3 LightGBM 模型
  calibration.json   # 阈值 0.8204679102935399、商品 log-odds 权重和商品系数
  accounts.npz       # Hollenbeck 验证集账号特征快照
```

仓库已在 `models/d3/` 中提供这三个冻结文件（含 SHA-256 和完整性校验记录），可以直接：

```bash
export D3_DEMO_DIRECTORY=/absolute/path/to/software_v1/models/d3
```

仓库只显式纳入 `experiments/precision90/reviewer_features_v2.npz` 这一份研究数据，用于复原演示账号名单所需的原始 reviewer id 和标签；该文件含研究数据，不得在演示界面、报告或对外材料中原样公开。其余原始数据（`public_reviews.zip`、`d2_graph_embeddings.npz`）仍不提交。`accounts.npz` 只包含 SHA-256 账号键、特征、`cold` 标记和商品列表，不包含原始 reviewer id 或评论文本。若需从研究数据重新生成 `accounts.npz`：

```bash
cd 项目代码/software_v1
python scripts/build_d3_demo_snapshot.py /path/to/fake-review-detection /path/to/d3-deployment --samples 5
```

脚本读取研究目录中的 `experiments/precision90/reviewer_features_v2.npz`、`d2_graph_embeddings.npz` 和 `_download/public_reviews.zip`，需要后端的 LightGBM、SciPy 和 scikit-learn 依赖。需要可直接填入表单的测试 ID 时，使用专门脚本；仓库根目录已按同样的相对结构提供该特征文件，可直接把仓库根当作研究目录：

```bash
cd 项目代码/software_v1
python scripts/list_d3_demo_accounts.py ../.. --fake 5 --honest 5
```

它会输出 fake/honest 账号、评论数、D3 分数和是否超过阈值。输出包含研究标签，不要把打印出的研究数据提交到仓库。

### 启动演示

```bash
cd backend
export DATABASE_URL=sqlite:///./runtime-d3.db
export JWT_SECRET_KEY=replace-with-at-least-32-random-characters
export D3_DEMO_DIRECTORY=/absolute/path/to/d3-deployment
alembic upgrade head
INITIAL_ADMIN_USERNAME=admin INITIAL_ADMIN_PASSWORD=replace-me PYTHONPATH=. python ../scripts/init_admin.py
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

设置 `D3_DEMO_DIRECTORY` 后，后端会优先加载 D3，不再要求 `MODEL_CONFIG_PATH`、`MODEL_CHECKPOINT_PATH`、`MODEL_MANIFEST_PATH` 或 PyTorch。批量 Worker 使用同一适配器：`python ../scripts/run_worker.py`（同样设置该环境变量）。

冻结验证快照上的可复现指标：7,353 个账号、1,100 个正例；在阈值 `0.8204679102935399` 下检出 241 个真阳性和 23 个假阳性，精确率 91.29%，召回率 21.91%。这些数字只说明该验证快照上的开发结果，不等同于正式生产指标，也不能替代人工审核。

## 本地开发

后端环境必须安装项目依赖并设置`DATABASE_URL`、JWT和模型环境变量：

```bash
cd backend
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

批量Worker单独启动：

```bash
cd backend
python ../scripts/run_worker.py
```

前端通过同源`/api`路径连接真实FastAPI；本地开发服务器会把该路径代理到`http://127.0.0.1:8000`：

```bash
cd frontend
npm ci
npm run dev
```

完整部署步骤见[操作说明](docs/user_manual.md)，架构边界见[架构文档](docs/architecture.md)，解释限制见[解释政策](docs/explainability_policy.md)。

## 验证边界

本机未安装PyTorch时，真实模型加载和前向测试会跳过；应在云端GPU环境完成。仓库不得填写无法核实的权重哈希、数据集哈希、模型指标或运行环境版本。
