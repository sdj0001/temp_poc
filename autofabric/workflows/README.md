# Workflows

## 通过配置创建新流程（无需写代码）

**推荐方式**：使用 **ConfigurableStepWorkflow**，用 JSON 配置定义流程，无需为每个流程写新的 workflow 代码。

### 如何新增一个流程

1. **在 `config/` 下新增一个 JSON 配置文件**，例如 `config/report_workflow.json`：
   - `workflow_type`: 流程类型名（与文件名一致即可）
   - `params`: 默认参数（可被启动时传入的 params 覆盖）
   - `steps`: 步骤列表，每步包含：
     - `id`: 步骤唯一 id（用于回退、表达式引用）
     - `type`: activity 名称（须在 Activity 注册表中存在）
     - `input`: 该 activity 的入参；值可用表达式：`${params.xxx}`、`${steps.步骤id.输出字段}`、`${workflow_id}`、`${run_id}`，支持内联如 `"${params.work_dir}/funds.zip"`
   - 最后一步可为 `"type": "signal"` 表示在此等待用户审核
   - 可选 `result`: `{ "success": {...}, "reject": {...} }`，用表达式定义通过/拒绝时的返回结构

2. **（可选）若需要新的 activity**：在 `work/activities.py` 里实现并注册，再在 `workflows/configurable.py` 的 `_ACTIVITY_REGISTRY` 里加一行。新流程的 config 即可使用该 activity，无需改 workflow 类。

3. **启动**：调用 `POST /workflows/start-by-config`，body 为 `{ "workflow_type": "report_workflow", "params": { ... } }`。后端会加载对应 config，把 steps 和 params 传给 ConfigurableStepWorkflow，**审核与回退能力自动生效**。

这样，新流程 = 新配置文件 + 必要时新 activity，**不需要**新写 workflow 类或“继承”代码。

---

## 回退功能（平台默认）

- **ConfigurableStepWorkflow**：所有按上面方式配置的流程，**默认具备**审核、拒绝、回到某步、人工修正后继续、审核/回退历史。
- 若你**必须**写自定义 workflow 类（例如复杂分支）：可继承 `WorkflowWithApprovalRollback`，实现 `get_rollback_step_ids()` 和 `run_steps_from()`，在 `run()` 里调用 `run_with_approval_rollback(input)`，即可复用同一套审核与回退逻辑。详见基类 docstring。

---

## 示例配置

见 `temporal/config/fund_package.json`：含 `steps` 的 `input` 表达式与 `result` 模板，以及 `send_approval_notification` + `signal` 作为审核点。
