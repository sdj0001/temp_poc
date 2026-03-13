# AutoFabric (Temporal 阶段一)

基于 Temporal OSS 的流程引擎，第一阶段实现：通用 workflow + JSON 配置、流程执行查看 UI（每步输入/输出/状态）、首个流程「Excel 复制 → 读 B3 → 按 fund name 重命名 → Excel 转 PDF → 满 4 个 PDF 压缩 → 用户审核」。

## 架构

- **流程引擎**: Temporal OSS（Python SDK）
- **后端**: FastAPI，负责启动 workflow、查询执行、发送审核 signal
- **前端**: React (Vite)，查看执行列表与详情（步骤输入/输出/状态）、启动流程、审核通过/拒绝
- **工作层**: `autofabric/work/` 独立可插拔，实现 copy、list_excel、read_excel_cell_b3、rename、zip 等 activities

## 首个流程步骤

1. 用户将多个 Excel 文件放入一个文件夹（手工）
2. 复制该文件夹到工作目录
3. 打开每个 Excel，读取 B3 格子（fund name）
4. 用 fund name 重命名复制后的文件
5. 将重命名后的 Excel 转为 PDF（需安装 LibreOffice）
6. 当且仅当 PDF 数量等于配置的期望数（默认 4）时，将 PDF 打成 zip
7. 等待用户审核 zip 内容后，通过 signal 通过/拒绝

## 环境要求

- Python 3.10+
- Node 18+（前端）
- Temporal Server（本地或 Docker）
- **LibreOffice**（用于 Excel 转 PDF：`soffice` 或 `libreoffice` 在 PATH 中）

## 快速开始

### 1. 启动 Temporal Server（Docker）

推荐使用项目内 docker-compose（含 Temporal 管理界面）：

```bash
cd temporal
docker compose up -d
```

- **Temporal 服务**: localhost:7233  
- **Temporal 管理界面**: http://localhost:8080（可查看 Namespace、Workflow 执行、Task Queue 等）

或仅启动 Server（无 UI）：`docker run -d -p 7233:7233 temporalio/auto-setup`

### 2. 后端与 Worker（在 `temporal` 目录下）

```bash
cd temporal
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export PYTHONPATH=$(pwd)

# 终端 1：Worker
python -m autofabric.worker

# 终端 2：FastAPI
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

或使用脚本（需先 `export PYTHONPATH=$(pwd)`）：

```bash
./run_worker.sh    # 终端 1
./run_backend.sh   # 终端 2
```

### 3. 前端

```bash
cd frontend
npm install
npm run dev
```

浏览器打开前端（如 http://localhost:5173），可：

- 启动新流程：填写输入目录、工作目录、期望文件数
- 在列表中点击某次执行查看详情
- 详情中查看每一步的输入、输出与状态
- 当流程等待审核时，可点击「通过」或「拒绝」

### 4. 用 Jan 示例数据测试流程

已在 `input/Jan` 下放了 4 个示例 Excel，B3 为 fund name（Fund Alpha / Beta / Gamma / Delta）：

```bash
# 生成示例文件（若尚未生成）
.venv/bin/python scripts/create_sample_excel.py

# 确保 Temporal、Worker、Backend 已启动后，用脚本启动一次流程
./scripts/run_jan_test.sh
```

或在 UI（http://localhost:5173）中「启动新流程」：
- 输入目录：`<temporal>/input/Jan`
- 工作目录：`<temporal>/work/jan_test`（或任意新目录）
- 期望文件数：4  

流程会复制 4 个 Excel → 按 B3 重命名为 Fund Alpha.xlsx 等 → 打 zip → 等待审核；在详情页点击「通过」或「拒绝」完成测试。

### 5. 配置说明

- 流程参数目前由启动时 API 传入（或见 `config/fund_package.json` 示例）。
- 第一阶段无流程配置 UI，JSON 由开发手工维护；后续可扩展为从该 JSON 驱动通用 workflow。

### 6. 抽象存储层与运行数据（步骤输入/输出）

步骤的输入与输出通过**抽象存储层**持久化，对上层透明；底层可实现为本地目录或 S3 等。

- **逻辑目录结构**（单一根目录，如 `store/`）：
  - `store/workflows/{workflow_id}/`：该流程的配置、PPT 模版等；`staging/input`、`staging/work` 为启动前上传与工作目录。
  - `store/runs/{workflow_id}/{run_id}/`：某次运行的数据；含 `input/`、`output/` 两个 run 级目录。
  - `store/runs/{workflow_id}/{run_id}/{step_id}/`：每一步的数据；含 `input.json`、`output.json`（参数）以及 `input/`、`output/` 两个子目录用于存放该步的文件，不删除，便于任意步骤重跑（rerun）。
- **本实现**：使用可配置的本地目录。存储根路径为 `AUTOFABRIC_STORAGE_ROOT`，或 `AUTOFABRIC_BASE/store`（默认即 temporal 下的 `store/`）。根目录下为 `workflows/` 与 `runs/`。
- **兼容**：若新存储中无数据，会回退读取旧路径 `work/_runs/{workflow_id}/{run_id}/{activity_id}.json`。
- Worker 在活动完成后写入；Backend 在返回执行详情时通过 `autofabric.run_store.read_step_io` 读取并合并到 steps。Worker 与 Backend 共用同一存储根即可。

### 7. 待审核邮件通知

流程在压缩完成后会进入「待用户批准」步骤，并发送一封审核通知邮件（若已配置 SMTP）。

- **配置文件**：`config/email.json`。默认收件人：`approval_to: "zjueman@qq.com"`。
- **发信条件**：需配置 `smtp_host`（及 `smtp_user`/`smtp_password` 如需要）。仅填 `approval_to` 不会发信。
- **环境变量**（可选）：`EMAIL_APPROVAL_TO`、`SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASSWORD`、`EMAIL_FROM`、`FRONTEND_URL`（邮件中的详情链接基地址）。
- 邮件中的链接格式：`{FRONTEND_URL}/#/workflow/{workflow_id}`，点击后直接打开该流程详情页进行审核。

## 测试（回退等平台能力）

```bash
cd temporal
export PYTHONPATH=$(pwd)
.venv/bin/python -m pytest tests/test_rollback_platform.py tests/test_rollback_api.py -v
```

- **test_rollback_platform.py**：用 Temporal 测试环境跑最小 workflow，验证「拒绝 → 回到某步 → 继续 → 通过」整条链路及 `review_history`。
- **test_rollback_api.py**：校验后端 signal 按 `workflow_id` 前缀选对 workflow 类、start-by-config 缺失配置返回 404。

## API 摘要

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/workflows/start` | 启动 FundPackageWorkflow，body: `input_dir`, `work_dir`, `expected_file_count`, `fund_name_cell?`, `zip_path?` |
| POST | `/workflows/start-by-config` | 按配置启动流程，body: `{ "workflow_type": "fund_package", "params": {...} }`，具备回退能力 |
| GET  | `/workflows` | 列出执行列表（含 FundPackage + ConfigurableStepWorkflow） |
| GET  | `/workflows/{workflow_id}` | 执行详情（status、result、steps、review_history、workflow_state） |
| POST | `/workflows/{id}/signal/review` | 审核，body: `{ "approved", "run_id?", "resume_from_step?", "comments?" }` |
| POST | `/workflows/{id}/signal/continue` | 人工修正后继续，body: `{ "run_id?", "comments?" }` |

## 目录结构

```
temporal/
├── input/
│   └── Jan/                    # 示例 Excel（B3=fund name），用于测试
│       ├── report_q1.xlsx
│       ├── report_q2.xlsx
│       ├── report_q3.xlsx
│       └── report_q4.xlsx
├── scripts/
│   ├── create_sample_excel.py  # 生成 input/Jan 示例文件
│   └── run_jan_test.sh         # 用 Jan 数据启动一次流程（需服务已启）
├── autofabric/           # 应用包
│   ├── storage/          # 抽象存储层（workflow 配置/模版、run 步骤 I/O）
│   │   ├── base.py       # 接口定义
│   │   └── local.py      # 本地目录实现
│   ├── run_store.py      # 步骤 I/O 读写（基于 storage）
│   ├── work/             # 可插拔工作层（activities）
│   │   └── activities.py
│   ├── workflows/        # Temporal 工作流定义
│   │   └── fund_package.py
│   ├── data.py           # 输入/输出 dataclass
│   └── worker.py         # Worker 入口
├── backend/              # FastAPI
│   └── main.py
├── frontend/              # React 前端
├── config/                # 流程 JSON 配置示例
│   └── fund_package.json
├── requirements.txt
├── run_worker.sh
├── run_backend.sh
└── README.md
```

## 默认目录与配置文件

启动流程时，**输入目录**和**工作目录**的默认值来自配置文件，且为 temporal 目录下的子目录：

- 配置文件：`config/defaults.json`
- 默认内容示例：
  ```json
  {
    "default_input_dir": "input",
    "default_work_dir": "work"
  }
  ```
  即默认输入目录为 `temporal/input`，工作目录为 `temporal/work`（路径会按 temporal 根目录解析为绝对路径后返回给前端）。

修改 `config/defaults.json` 中的 `default_input_dir`、`default_work_dir` 即可更改默认值（可为相对 temporal 的路径，如 `"input"`、`"work/run1"`）。

- 环境变量（可选）：
  - `AUTOFABRIC_BASE`：temporal 根目录，用于解析相对路径（默认取配置文件所在上级目录）
  - `AUTOFABRIC_STORAGE_ROOT`：存储层根目录（即 `store`；未设置时使用 `AUTOFABRIC_BASE/store`），其下为 `workflows/`、`runs/`
  - `AUTOFABRIC_DEFAULTS_CONFIG`：默认值配置文件的完整路径，覆盖默认的 `config/defaults.json`

## 环境变量

- `TEMPORAL_HOST`, `TEMPORAL_PORT`: Temporal 服务地址（默认 `localhost:7233`）
- `TEMPORAL_TASK_QUEUE`: 任务队列（默认 `autofabric-task-queue`）
- 前端可选 `VITE_API_BASE`：API 根路径（默认 `/api`，由 Vite 代理到后端）
