# 架构与模块边界

## 模块划分（高内聚、低耦合）

| 模块 | 职责 | 依赖 | 配置入口 |
|------|------|------|----------|
| **frontend** | React SPA：流程列表/详情、创建 run、步骤 I/O、审核、工具列表 | 仅通过 `api.js` 调用后端 | `VITE_API_BASE` |
| **backend** | FastAPI：启动/列表/详情、信号（审核、上传完成、密码）、配置/工具 API | autofabric、config、tools（只读） | `TEMPORAL_HOST`、`TEMPORAL_PORT`、`TEMPORAL_TASK_QUEUE`、`AUTOFABRIC_BASE`、`AUTOFABRIC_DEFAULTS_CONFIG` |
| **autofabric** | 引擎：Temporal 工作流、Activities、Worker、存储、run_store | config、tools（执行时） | 同上 + `AUTOFABRIC_STORAGE_ROOT`、邮件 config |
| **tools** | 工具库：BaseTool、Registry、内置/工作流工具 | 无（仅契约：StoreInterface、ToolExecutionContext） | 由引擎注入上下文 |
| **config** | 静态配置：`defaults.json`、`email.json`、`{workflow_type}.json` | 无 | 文件路径由 backend/autofabric 通过 `config/` 或 env 解析 |

- **tools** 不依赖 workflow 名称或 backend URL，仅通过执行上下文获取路径与存储。
- **backend** 通过 `config/{workflow_type}.json` 加载工作流定义；`get_workflow_config` 返回 `rollback_step_ids`、`approval_step_id`，前端据此渲染，无需写死步骤 ID。
- **frontend** 的 rollback/approval 逻辑优先使用 `data.workflow_state` 与 `getWorkflowConfig(workflow_type)`，仅在不具备时回退到默认常量。

## 可配置项汇总

- **Temporal**：`TEMPORAL_HOST`、`TEMPORAL_PORT`、`TEMPORAL_TASK_QUEUE`（Worker 与 backend 共用）。
- **存储与路径**：`AUTOFABRIC_BASE`、`AUTOFABRIC_STORAGE_ROOT`、`AUTOFABRIC_DEFAULTS_CONFIG`；config 目录为 `{project_root}/config`。
- **工作流定义**：`config/{workflow_type}.json`（steps、params、result）；可选 `rollback_step_ids`、`approval_step_id`（缺失时由 backend 从 steps 推导）。
- **API 基地址**：前端构建时 `VITE_API_BASE`（默认 `/api`）。
- **邮件**：`config/email.json` + env `EMAIL_APPROVAL_TO`、`SMTP_*`、`FRONTEND_URL`。

## 扩展新工作流类型

1. 在 `config/` 下新增 `{workflow_type}.json`（含 `steps`、可选 `rollback_step_ids`、`approval_step_id`）。
2. 若为配置驱动：使用 `POST /workflows/start-by-config`，backend 根据 config 启动 `ConfigurableStepWorkflow`。
3. 若需自定义逻辑：在 autofabric 中实现新 workflow 类并注册；backend 的 create-run 当前仅支持 `fund_package`，扩展时需在 backend 增加允许的 `workflow_type` 或从 config 列表推导。
4. 前端：流程详情页通过 `data.workflow_type` 拉取 `getWorkflowConfig(workflow_type)`，自动获得 rollback/approval 配置，无需改前端常量。
