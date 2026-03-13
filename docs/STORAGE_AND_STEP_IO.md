# 存储结构与步骤输入/输出说明

本文档说明：上传文件存放位置、create-run 创建的目录结构、run_id 解析方式，以及各步骤如何看到自己的 input/output。

---

## 运维说明（必读）

- **代码改动后必须重启 backend（及 worker）** 才能生效；否则列表/上传仍可能走旧逻辑或找不到 run。
- **只有「新建的 run」** 才会使用简化目录（仅 `run_metadata.json`、`steps/`、`output/`）；**旧 run 仍可能有** `initial_input/`、`upload/`、`input/`、`final_output/` 等，属历史结构，可忽略或手动清理。
- **若上传后「上传文件」列表仍为空**：请先确认已重启并**新建一个 run** 再上传；若仍空，查看 backend 日志是否有 `save_workflow_index failed` 或 `list_step_files upload empty`，便于排查 index 未写入或 run 解析错误。

---

## 1. 上传文件存放位置

- **上传步骤（Upload）**：用户在前端「上传」步骤中上传的文件，通过接口  
  `POST /workflows/{workflow_id}/runs/{run_id}/steps/upload/upload?subdir=input`  
  写入 **该 run 下 upload 步骤的 input 目录**。
- 后端使用 `storage.get_step_artifact_dir(workflow_name, storage_run_id, "upload", "input")` 得到目录并写入文件。
- 因此：**上传的 4 个文件会出现在「本 run → upload 步骤 → input」目录下**，数据面板应通过「列出该步骤 input 文件」+「按文件名下载」来展示。

---

## 2. 目录结构（create-run 后，已简化）

- **新布局（workflow-runs）**  
  - 路径：`store/workflow-runs/<workflow_definition_id>/<workflow_id_business>/<run_id>/`
  - 其中 `run_id` 为 **storage_run_id**（创建 run 时生成的 8 位 hex），不是 Temporal 的 run_id。
  - 索引：`workflow-runs/<workflow_definition_id>/runs.json` 内容为 `{ "<storage_run_id>": "<workflow_id_business>" }`，用于按 storage_run_id 找到对应 run 目录。
  - **run 目录内（仅保留有用项）**：
    - `run_metadata.json`：run 元数据（状态、时间等）
    - `steps/01_upload/`、`steps/02_xxx/`…：每步的 `input/`、`output/`、`logs/`，以及 `input.json`、`output.json`（步骤结构化 I/O）
    - `output/`：run 级工作目录（如 FundPackage 的 work_dir，活动写 Excel/PDF/zip 等中间文件）
  - **不再创建**：`initial_input/`、run 级 `input/`、`upload/`、`final_output/`（历史遗留或未使用；若需可由 API 按需创建）。

- **关于曾出现的其它目录**（旧 run 或其它流程可能仍有）：
  - `initial_input/`：早期设计用于「初始参数」；现上传直接进 `steps/01_upload/input/`，故不再使用。
  - `upload/`：早期上传暂存区；现上传接口直接写 `steps/upload/input/`，故不再使用。
  - `input/`、`final_output/`：run 级输入/最终结果；当前流程只用 `steps/` 与 run 级 `output/`，故未使用。
  - 目录名 `1`：若步骤定义里曾有 `id: 1`，会生成 `steps/1/`；当前 fund_package 使用 `01_upload`、`02_...` 等，新 run 不会出现 `1`。

- **旧布局（legacy）**  
  - 当该 run 不在 workflow-runs 中时，回退到：  
    `store/runs/<workflow_name>/<run_id>/`

- **run_id 映射**  
  - Temporal 返回的 **temporal_run_id** 与存储使用的 **storage_run_id** 可能不同。
  - 映射保存在：`store/workflows/<workflow_name>/run_mapping.json`，格式为 `run_ids: { "<temporal_run_id>": "<storage_run_id>" }`。
  - 列表/上传/下载步骤文件时，会先把请求里的 run_id（即 temporal_run_id）解析成 storage_run_id，再访问上述目录。

---

## 3. run_id 解析（列表/上传/下载步骤文件）

- 请求中：`workflow_id` = Temporal workflow id，`run_id` = Temporal 返回的 run_id（temporal_run_id）。
- 解析逻辑（后端 `_storage_run_id(workflow_id, run_id)`）：
  1. `workflow_name = resolve_workflow_name(workflow_id)`（从 workflow_index 查）。
  2. `storage_run_id = resolve_run_id_for_storage(workflow_name, temporal_run_id)`  
     - 读取 `workflows/<workflow_name>/run_mapping.json`，取 `run_ids[temporal_run_id]`；没有则返回原值。
  3. **若** `storage_run_id == temporal_run_id`（说明没有映射到）：  
     - 使用 **index 回退**：`storage_run_id = resolve_run_id_from_index(workflow_id)`  
     - 即从 workflow_index 中该 workflow_id 对应的 `run_id`（创建时写入的 storage_run_id）。
- 之后所有步骤文件 API（list / upload / serve）都使用 `(workflow_name, storage_run_id)` 访问 `get_step_artifact_dir` / `list_step_artifact_files`，从而**与上传写入的目录一致**，数据面板能正确看到 4 个文件并可下载。

---

## 4. 各步骤如何看到自己的 input 和 output

- **存储层面（每个 step 一个目录）**  
  - 路径：`run_dir/steps/<step_dir_name>/`，例如 `01_upload`、`02_zip_folder`。  
  - 每步目录下：
    - `input/`：该步骤的输入文件（如 upload 的 4 个文件）。
    - `output/`：该步骤的输出文件。
    - `input.json` / `output.json`（或 `io.json`）：该步骤的结构化输入/输出（引擎写入）。
  - 步骤之间通过引擎「上一步 output → 下一步 input」的链式写入来传递数据；每步只读写自己的 `steps/<step_dir_name>/input|output`。

- **前端数据面板**  
  - **Input**：  
    - 对于 upload 步骤：调用 `GET .../steps/upload/files`，用返回的 `input` 列表渲染文件列表，并用 `GET .../steps/upload/file?subdir=input&name=xxx` 做下载。  
    - 其他步骤可同时使用：`step.input`（历史/存储中的结构化 input）与 `stepDirFiles.input`（同上 API 返回的 input 文件列表）。  
  - **Output**：  
    - 使用 `step.output`（历史/存储中的结构化 output）与 `stepDirFiles.output`（同上 API 的 output 文件列表）。  
  - 这样**每一步都只展示本步骤的 input/output**，不会混用其他步骤的数据。

- **小结**  
  - 上传文件 → 写入 **upload 步骤的 input 目录**。  
  - 列表/下载使用同一套 run_id 解析（run_mapping + index 回退），保证看到的目录与上传一致。  
  - 每步的 input/output 来自：本步的 `steps/<step_dir_name>/input|output` 目录 + 本步的 input.json/output.json；数据面板按 step 维度请求并展示，确保每步只看到自己的 input 和 output。
