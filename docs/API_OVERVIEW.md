## AutoFabric API 总览

本文档汇总当前后端 `backend/main.py` 暴露的主要 HTTP 接口，按**使用场景**组织，涵盖：

- **运行状态 / 健康检查**
- **Workflow 运行实例：创建、启动、列表、详情、清理**
- **步骤级文件与日志**
- **信号（审核、上传完成、ZIP 密码）**
- **Tools / 计算引擎 / 配置**

所有接口默认前缀为前端的 `API_BASE`（`VITE_API_BASE`，默认 `/api`）。

---

## 1. 健康检查

- **GET `/health`**
  - **用途**：检查后端与 Temporal 连接状态。
  - **响应**
    - `status`: `"ok"` 固定字符串。
    - `temporal_connected`: `true/false`，指示 Temporal Client 是否连接成功。
  - **典型 UI**
    - 顶部/侧边栏系统状态指示灯。
    - 当 `temporal_connected=false` 时，启动/审批等操作前应给予明显提示。

---

## 2. Workflow 运行实例

### 2.1 列表：获取所有运行实例

- **GET `/workflows`**
  - **用途**：执行列表页（历史运行）。
  - **响应**
    - `workflows`: `Array<WorkflowSummary>`
      - `workflow_id`: string，Temporal workflow id（如 `fund-pkg-...` 或 `cfg-...`）。
      - `run_id`: string，Temporal run id。
      - `workflow_type`: string，业务类型（如 `fund_package`）。
      - `status`: string，工作流状态（已归一化，例如 `RUNNING` / `COMPLETED` / `FAILED`）。
      - `start_time`: string\|null，ISO8601。
      - `close_time`: string\|null，ISO8601。
  - **典型 UI**
    - 表格：workflow_id、workflow_type、状态、开始/结束时间。
    - 点击某一行跳转到详情页（`GET /workflows/{workflow_id}`）。

### 2.2 清理旧实例

- **POST `/workflows/cleanup`**
  - **用途**：批量清理旧的运行实例。
  - **请求体 `CleanupRequest`**
    - `keep`: number，保留最近多少个已完成实例；默认 `2`；`0` 表示删除所有已完成。
    - `delete_running`: boolean，`keep=0` 且该值为 `true` 时，同时终止运行中的实例。
  - **响应**
    - `kept`: number，保留的 completed 数量。
    - `deleted_count`: number，被删除（含删除失败尝试）的条目数。
    - `deleted`: Array<string \| { workflow_id, error? }>，被删除的 workflow_id 列表或带错误信息的对象。
  - **典型 UI**
    - 运维/管理页面上的「清理历史运行」功能。
    - 提供输入框（keep）、勾选框（delete_running），执行后用对话框呈现删除结果。

---

## 3. 创建 / 启动 Workflow

### 3.1 按配置创建并启动（推荐入口）

- **POST `/workflows/create-run`**
  - **用途**
    - 基于 `config/{workflow_type}.json` 创建 run 目录并启动 Workflow。
    - 对 `FundPackageWorkflow` 和 `ConfigurableStepWorkflow` 均适用。
  - **请求体 `CreateRunRequest`**
    - `run_name`: string\|null，可选，运行名称；为空则自动生成（`workflow_type_YYYY-MM-DD_HHMM`）。
    - `workflow_type`: string，配置文件名（不含 `.json`），如 `"fund_package"`、`"transaction_summary"`。
  - **行为**
    - 加载 `config/{workflow_type}.json`，根据其中的 `workflow_type` 字段决定具体 Workflow 类：
      - `"FundPackageWorkflow"`：走基金打包流程。
      - `"ConfigurableStepWorkflow"`：走通用配置驱动流程。
    - 在存储中调用 `create_run_dir` 创建：
      - `workflow-runs/<def_id>/<workflow_id>/<run_id>/run_metadata.json`
      - `steps/<step>/input|output|logs/step_metadata.json`
      - `output/`（run 级工作目录）。
  - **响应**
    - `workflow_id`: string，新启动的 workflow id（`fund-pkg-...` 或 `cfg-...`）。
    - `run_id`: string，新 run 的 Temporal run id（32 位 hex）。
    - `run_name`: string，最终使用的运行名称。
  - **典型 UI**
    - 「新建运行」对话框：
      - 下拉选择 `workflow_type`（可用 `/config/workflows` 填充）。
      - 可编辑 `run_name`。
    - 创建成功后跳转详情页：`/#/workflow/{workflow_id}`。

### 3.2 直接启动 FundPackageWorkflow（非配置驱动）

- **POST `/workflows/start`**
  - **用途**
    - 用于直接启动 `FundPackageWorkflow`。
    - 支持两种方式：
      1. 通过预先存在的 `workflow_id` + 存储中的 staging 目录启动（legacy）。
      2. 通过显式的 `input_dir` + `work_dir` 启动。
  - **请求体 `FundPackageStartRequest`**
    - `workflow_id`: string\|null，可选。若存在，后端会解析出对应 run 的输入/工作目录。
    - `run_name`: 保留字段，当前实现未使用。
    - `input_dir`: string\|null，当 `workflow_id` 为空时必填。
    - `work_dir`: string\|null，当 `workflow_id` 为空时必填。
    - `expected_file_count`: number，默认 4。
    - `fund_name_cell`: string，默认 `"B3"`。
    - `zip_path`: string\|null，自定义 ZIP 输出路径（可选）。
  - **响应**
    - `workflow_id`: string（`fund-pkg-...`）。
    - `run_id`: string（标准化后的 run id）。
  - **典型 UI**
    - 高级/调试入口；普通用户推荐使用 `create-run + 上传 + signal-upload-complete`。

### 3.3 完全配置驱动启动（ConfigurableStepWorkflow）

- **POST `/workflows/start-by-config`**
  - **用途**
    - 按照 `config/{workflow_type}.json` 中的 `steps`、`params`、`result` 启动通用的 `ConfigurableStepWorkflow`。
  - **请求体 `StartByConfigRequest`**
    - `workflow_type`: string，如 `"fund_package"`。
    - `params`: object，启动时的参数，会和 config.params 合并（后者为默认值）。
  - **响应**
    - `workflow_id`: string（以 `cfg-` 开头）。
    - `run_id`: string。
  - **典型 UI**
    - 面向专家/配置用户的「按配置启动」按钮：允许在 UI 中编辑 params 后直接启动。

### 3.4 从已完成运行的某一步重新执行

- **POST `/workflows/replay-from-step`**
  - **用途**
    - 对于已完成的 `FundPackageWorkflow`，从某一个步骤开始重新执行（回退+重跑）。
  - **请求体 `StartFromStepRequest`**
    - `source_workflow_id`: string，原始 `fund-pkg-...`。
    - `step_index`: number，0~5，表示上传/五个活动步骤列表中的索引。
  - **响应**
    - `workflow_id`: string，新 workflow id。
    - `run_id`: string，新 run id。
    - `from_step_index`: number，实际起始步骤索引。
    - `source_workflow_id`: string，原 run 的 id。
  - **典型 UI**
    - 在详情页步骤列表中，每一个可回滚步骤右侧添加「从此步骤重新执行」操作。
    - 点击后弹窗确认，成功后跳转到新 `workflow_id` 的详情页。

---

## 4. Workflow 详情与导出

### 4.1 获取 Workflow 详情

- **GET `/workflows/{workflow_id}`**
  - **用途**
    - 详情页核心接口：状态、结果、步骤列表、审核历史、当前等待状态等。
  - **响应（关键字段）**
    - `workflow_id`: string。
    - `workflow_type`: string（如 `fund_package`）。
    - `run_id`: string。
    - `status`: string（如 `RUNNING` / `COMPLETED` / `FAILED`）。
    - `start_time` / `close_time`: string\|null。
    - `result`: any；对于 FundPackage 包含 `zip_file` / `work_dir` / `review_history` 等。
    - `steps`: Array\<Step\>，每个步骤包含：
      - `step_id`: string，标准化的步骤 ID（fund-pkg 会包括 `"upload"` / `"list_excel_files"` / ... / `"approval"`）。
      - `activity_id`: string，可为空。
      - `name`: string，显示名称。
      - `status`: string，`RUNNING` / `COMPLETED` / `FAILED` / `PENDING`。
      - `input`: any，结构化输入（从 Temporal history + run_store 合并）。
      - `output`: any，结构化输出。
    - `review_history`: Array\<ReviewRecord\>，审核记录（通过/拒绝、回退到哪一步、备注等）。
    - `waiting_for`: object\|null，当前等待的 Tool UI 状态（例如 `{ tool_ui: "zip_password", ... }`）。
    - `waiting_zip_password`: boolean，是否正在等待 ZIP 密码。
    - `zip_require_password`: boolean，此 run 是否启用 ZIP 加密。
    - `workflow_state`: object\|null，Workflow 内部状态（包括 phase、review_history 等）。
  - **典型 UI**
    - 顶部：状态条、基本信息（类型、开始/结束时间、是否加密 ZIP）。
    - 中间：步骤时间线/列表，可展开查看 input/output 与相关文件。
    - 右侧：根据 `waiting_for` 渲染工具 UI（如 ZIP 密码输入框），以及审批区。

### 4.2 导出步骤与结果 JSON

- **GET `/workflows/{workflow_id}/export`**
  - **用途**
    - 导出当前 run 的简化 JSON 报表（步骤 + 结果）。
  - **响应**
    - 下载 JSON 文件，内容包含：
      - `workflow_id`
      - `run_id`
      - `status`
      - `result`
      - `steps`
  - **典型 UI**
    - 详情页右上角「导出 JSON」按钮，调用前端 `getExportStepsUrl(workflowId)`。

### 4.3 汇总 Workflow 产出文件

- **GET `/workflows/{workflow_id}/artifacts`**
  - **用途**
    - 汇总各步骤 output 中的 PDF/ZIP 等文件，便于集中展示。
  - **响应**
    - `workflow_id`: string。
    - `artifacts`: Array\<{ step_name, step_id, files }\>：
      - `files`: Array\<{ path, name, type, exists }\>：
        - `path`: string，绝对路径。
        - `name`: string，文件名。
        - `type`: `"zip"` \| `"file"`。
        - `exists`: boolean，文件是否仍存在于文件系统。
    - `work_dir`: string\|null，若 `result` 中存在 `work_dir` 则返回。
  - **典型 UI**
    - 详情页的「产出文件」Tab：
      - 按步骤分组显示文件。
      - 若 `exists=false`，提示「文件已不存在（可能被重命名或删除）」。

### 4.4 下载最终 ZIP（FundPackage）

- **GET `/workflows/{workflow_id}/download`**
  - **用途**
    - 对于已完成的 FundPackageWorkflow，直接下载结果 ZIP。
  - **前置条件**
    - Workflow `status == COMPLETED`。
    - `result.zip_file` 不为空且在允许的路径范围内。
  - **响应**
    - `application/zip` 文件。
  - **典型 UI**
    - 详情页顶部显著的「下载 ZIP」按钮，使用前端 `getDownloadZipUrl(workflowId)`。

### 4.5 按路径下载 Workflow 产出文件

- **GET `/workflows/{workflow_id}/file?path={abs_path}`**
  - **用途**
    - 按绝对路径（URL 编码）下载步骤 output 中出现过的任意文件（安全检查限制为当前 workflow 的 artifacts）。
  - **参数**
    - `workflow_id`: 路径参数。
    - `path`: query，绝对路径，需 URL 编码。
  - **响应**
    - 文件内容（二进制），MIME 类型根据扩展名推断（PDF 会用 `application/pdf`）。
  - **典型 UI**
    - 在「产出文件」或步骤详情中，将 `file.path` 传给前端 `getWorkflowFileUrl(workflowId, path)` 生成下载链接。

---

## 5. 步骤级文件与日志

### 5.1 列出步骤的 input / output 文件

- **GET `/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/files`**
  - **用途**
    - 详情页中某一具体步骤的文件列表（input & output）。
  - **响应**
    - `workflow_id` / `run_id` / `step_id`: string。
    - `input`: Array\<{ name: string }\>。
    - `output`: Array\<{ name: string }\>。
  - **典型 UI**
    - 在步骤展开区域显示两个列表（输入文件 / 输出文件）。
    - 每个文件使用 `getStepFileUrl` 生成下载链接。

### 5.2 下载步骤 input/output 目录中的文件

- **GET `/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/file?subdir=input|output&name=xxx`**
  - **用途**
    - 下载上一步列出的步骤文件。
  - **参数**
    - `workflow_id` / `run_id` / `step_id`。
    - `subdir`: `"input"` \| `"output"`。
    - `name`: 文件名（不允许路径穿越）。
  - **典型 UI**
    - 前端工具函数：`getStepFileUrl(workflowId, runId, stepId, subdir, name)`。

### 5.3 上传文件到步骤 input/output

- **POST `/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/upload?subdir=input|output`**
  - **用途**
    - 向某个步骤的 `input/` 或 `output/` 目录上传文件。
    - 包括初始上传（01_upload）和人工修正阶段的文件替换。
  - **请求**
    - `multipart/form-data`，字段 `file` 为上传内容。
    - query 参数 `subdir` 默认为 `"input"`。
  - **响应**
    - `workflow_id` / `run_id` / `step_id` / `subdir` / `filename`。
  - **典型 UI**
    - 上传步骤 UI：文件选择 + 上传按钮。
    - 人工修复 UI：在某个步骤下允许重新上传修正版文件。

### 5.4 列出步骤日志文件

- **GET `/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/logs`**
  - **用途**
    - 列出当前步骤的日志文件（如 `run.log`）。
  - **响应**
    - `logs`: Array\<{ name: string }\>。
  - **典型 UI**
    - 步骤详情中增加「日志」小节，展示日志文件名列表。

### 5.5 下载步骤日志文件

- **GET `/workflows/{workflow_id}/runs/{run_id}/steps/{step_id}/logs/{name}`**
  - **用途**
    - 下载/查看某个 log 文件。
  - **参数**
    - `name`: 文件名（安全过滤，禁止路径穿越）。
  - **典型 UI**
    - 使用前端 `getStepLogUrl(workflowId, runId, stepId, name)` 打开新窗口或内嵌查看。

---

## 6. 信号（审核 / 上传完成 / ZIP 密码）

### 6.1 审核通过 / 拒绝

- **POST `/workflows/{workflow_id}/signal/review`**
  - **用途**
    - 用户在详情页对 run 进行「通过」或「拒绝」（可选择回退步骤、填写备注）。
  - **请求体 `ReviewSignalRequest`**
    - `approved`: boolean，`true`=通过；`false`=拒绝。
    - `run_id`: string\|null，可选；为空则后端自动解析当前 run。
    - `resume_from_step`: string\|null（仅拒绝时有意义），如 `"read_excel_cell_b3"`。
    - `comments`: string\|null，审核备注。
  - **响应**
    - `{ "ok": "signal sent", "workflow_id": "...", "run_id": "..." }`
  - **典型 UI**
    - 当审批步骤（`approval`）状态为 `RUNNING` 时，在右侧展示：
      - 单选/按钮：通过 / 拒绝。
      - 下拉：回退到哪个步骤（数据来源 `/config/workflows/{workflow_type}` 的 `rollback_step_ids`）。
      - 文本域：备注。

### 6.2 上传完成 signal

- **POST `/workflows/{workflow_id}/signal/upload-complete`**
  - **用途**
    - 用户在完成所有文件上传后，告知 workflow 可以从上传步骤继续执行。
  - **请求体 `UploadCompleteSignalRequest`**
    - `run_id`: string\|null，可选；为空则从当前描述推断。
  - **响应**
    - `{ "ok": "signal sent", "workflow_id": "...", "run_id": "..." }`
  - **典型 UI**
    - 在 upload 步骤（上传区）显示「上传完成，开始处理」按钮。
    - 仅在 workflow 处于运行态且上传步骤尚未标记为 COMPLETED 时可点击。

### 6.3 ZIP 密码 signal

- **POST `/workflows/{workflow_id}/signal/zip-password`**
  - **用途**
    - 当配置 `zip_require_password=true` 时，流程在打 ZIP 前会进入等待状态，要求用户输入密码继续。
  - **请求体 `ZipPasswordSignalRequest`**
    - `run_id`: string\|null，可选；为空则从当前描述推断。
    - `password`: string，必填，非空。
  - **响应**
    - `{ "ok": "signal sent", "workflow_id": "...", "run_id": "..." }`
  - **典型 UI**
    - 当 `/workflows/{id}` 返回 `waiting_zip_password=true` 或 `waiting_for.tool_ui == "zip_password"` 时：
      - 显示密码输入框 + 确认按钮，提示「请输入 ZIP 密码」。

> 说明：`/workflows/{workflow_id}/signal/continue` 在后端当前是注释掉的（暂不暴露），前端旧代码中存在对应封装但不会生效；推荐使用 `signal/review` + `resume_from_step` 实现回退重跑。

---

## 7. Tools 与计算引擎

### 7.1 列出所有 Tools

- **GET `/tools`**
  - **用途**
    - 整合 `autofabric.tools` 与 `tools` 模块中注册的所有 Tool 元数据，供前端展示和配置使用。
  - **响应**
    - `tools`: Array\<ToolMeta\>，常见字段：
      - `id`: string。
      - `name`: string。
      - `description`: string。
      - `category`: string。
      - `params`: array（老的 autofabric tools）或
      - `input_schema` / `config_schema`: JSON Schema（新的 tools 模块）。
  - **典型 UI**
    - 「Tools 列表」页面：展示工具名、说明、参数说明。
    - 后续可在「配置 Workflow」界面中使用这些元数据构造表单。

### 7.2 计算因子列表

- **GET `/compute/factors`**
  - **用途**
    - 计算引擎中注册的所有「计算因子」元数据，用于交易汇总等场景。
  - **响应**
    - `factors`: Array\<FactorMeta\>（结构由 `autofabric.compute` 决定，一般包含 id/name/description/params_schema/category）。
  - **典型 UI**
    - 「计算引擎」/「报表」相关的配置页。

---

## 8. Workflow 配置（定义层 API）

### 8.1 配置的 Workflow 列表

- **GET `/config/workflows`**
  - **用途**
    - 枚举当前系统中可用的 workflow 定义（基于 `config/*.json`）。
  - **响应**
    - `workflows`: Array\<{ workflow_type, description, steps_count, params }\>：
      - `workflow_type`: string，对应配置文件名。
      - `description`: string，对该流程的说明。
      - `steps_count`: number，steps 数量。
      - `params`: object，默认参数对象。
  - **典型 UI**
    - 「流程定义」列表页。
    - 「新建运行」对话框中的 workflow_type 下拉列表数据源。

### 8.2 单个 Workflow 类型的完整配置

- **GET `/config/workflows/{workflow_type}`**
  - **用途**
    - 获取某个 workflow 类型的完整配置，包括：
      - steps / params / result（来自配置文件）。
      - rollback_step_ids / approval_step_id（若未手工指定则由后端从 steps 推断）。
  - **响应**
    - config 对象，包含至少：
      - `steps`: array。
      - `params`: object。
      - `result`: object\|null。
      - `rollback_step_ids`: array。
      - `approval_step_id`: string。
  - **典型 UI**
    - 配置详情页，用于展示步骤列表和「可回滚步骤」/「审批步骤」。
    - 详情页审批区/回退选择下拉框的数据来源。

---

## 9. Worker → Backend 的内部 I/O 上报

> 对前端/产品来说是内部接口，一般不需直接调用，文档仅为完整性。

- **POST `/workflows/{workflow_id}/steps/io`**
  - **用途**
    - Worker 在执行 activity 完成时，向后端上报该 activity 的 `input` / `output`，后端缓存到 `_step_io_store`，以便 `/workflows/{workflow_id}` 在解析 Temporal history 时合并展示。
  - **请求体 `StepIORecord`**
    - `activity_id`: string。
    - `input`: any。
    - `output`: any。
  - **响应**
    - `{ "ok": "recorded", "workflow_id": "...", "activity_id": "..." }`

