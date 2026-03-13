const API_BASE = import.meta.env.VITE_API_BASE || '/api';

async function request(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const res = await fetch(url, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || JSON.stringify(err));
  }
  return res.json();
}

export async function listWorkflows() {
  return request('/workflows');
}

/** 清理旧流程。options.keep 保留最近几条已完成（默认 2）；keep=0 删除全部已完成；options.deleteRunning 为 true 时同时终止运行中的流程 */
export async function cleanupWorkflows(options = {}) {
  const body = {
    keep: options.keep !== undefined ? options.keep : 2,
    delete_running: options.deleteRunning === true,
  }
  return request('/workflows/cleanup', { method: 'POST', body: JSON.stringify(body) });
}

export async function getWorkflow(workflowId) {
  return request(`/workflows/${workflowId}`);
}

export async function startWorkflow(body) {
  return request('/workflows/start', { method: 'POST', body: JSON.stringify(body) });
}

/** 审核：通过/拒绝；拒绝时可选回到某一步（resumeFromStep）和备注（comments） */
export async function signalReview(workflowId, approved, runId, resumeFromStep, comments) {
  return request(`/workflows/${workflowId}/signal/review`, {
    method: 'POST',
    body: JSON.stringify({
      approved,
      run_id: runId || undefined,
      resume_from_step: resumeFromStep || undefined,
      comments: comments || undefined,
    }),
  });
}

/** 人工修正后继续执行（从之前选择的步骤重新跑） */
export async function signalContinue(workflowId, runId, comments) {
  return request(`/workflows/${workflowId}/signal/continue`, {
    method: 'POST',
    body: JSON.stringify({ run_id: runId || undefined, comments: comments || undefined }),
  });
}

/** 默认输入目录、工作目录（可由配置文件修改） */
export async function getConfigDefaults() {
  return request('/config/defaults');
}

/** 准备启动：创建 staging 目录，返回 workflow_id。（旧流程；推荐使用 createRun） */
export async function prepareStart(runName, workflowType = 'fund_package') {
  return request('/workflows/prepare-start', {
    method: 'POST',
    body: JSON.stringify({ run_name: runName || undefined, workflow_type: workflowType }),
  });
}

/** 创建 run：创建 run 目录（含 upload/input），启动 workflow 并停在「上传」步骤；返回 workflow_id、run_id */
export async function createRun(runName, workflowType = 'fund_package') {
  return request('/workflows/create-run', {
    method: 'POST',
    body: JSON.stringify({ run_name: runName || undefined, workflow_type: workflowType }),
  });
}

/** 上传完成：发送 signal，使 workflow 从「上传」步骤继续执行（如 list_excel_files） */
export async function signalUploadComplete(workflowId, runId) {
  return request(`/workflows/${encodeURIComponent(workflowId)}/signal/upload-complete`, {
    method: 'POST',
    body: JSON.stringify({ run_id: runId || undefined }),
  });
}

/** 输入 ZIP 密码：发送 signal，使 workflow 在「打包 ZIP」步骤用该密码加密后继续 */
export async function signalZipPassword(workflowId, runId, password) {
  return request(`/workflows/${encodeURIComponent(workflowId)}/signal/zip-password`, {
    method: 'POST',
    body: JSON.stringify({ run_id: runId || undefined, password: password || '' }),
  });
}

/** 上传文件到 workflow 的 staging input（启动前） */
export async function uploadStagingFile(workflowId, file) {
  const API_BASE = import.meta.env.VITE_API_BASE || '/api';
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/workflows/${encodeURIComponent(workflowId)}/upload`, {
    method: 'POST',
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

/** 上传文件到某一步的 input 或 output 目录 */
export async function uploadStepFile(workflowId, runId, stepId, file, subdir = 'input') {
  const API_BASE = import.meta.env.VITE_API_BASE || '/api';
  const form = new FormData();
  form.append('file', file);
  const url = `${API_BASE}/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/upload?subdir=${encodeURIComponent(subdir)}`;
  const res = await fetch(url, { method: 'POST', body: form });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

/** 列出某步骤 input/output 目录中的文件（用于详情面板） */
export async function getStepDirFiles(workflowId, runId, stepId) {
  return request(
    `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/files`
  );
}

/** 步骤目录中文件的查看/下载 URL（subdir=input|output, name=文件名） */
export function getStepFileUrl(workflowId, runId, stepId, subdir, name) {
  const API_BASE = import.meta.env.VITE_API_BASE || '/api';
  return `${API_BASE}/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/file?subdir=${encodeURIComponent(subdir)}&name=${encodeURIComponent(name)}`;
}

/** 列出某步骤的日志文件（run.log 等） */
export async function getStepLogs(workflowId, runId, stepId) {
  return request(
    `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/logs`
  );
}

/** 步骤日志文件的 URL（name=文件名，如 run.log） */
export function getStepLogUrl(workflowId, runId, stepId, name) {
  const API_BASE = import.meta.env.VITE_API_BASE || '/api';
  return `${API_BASE}/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/logs/${encodeURIComponent(name)}`;
}

/** 从已完成的流程的某一步重新执行：会启动一个新 run，从该步开始跑后续步骤 */
export async function startWorkflowFromStep(sourceWorkflowId, stepIndex) {
  return request('/workflows/replay-from-step', {
    method: 'POST',
    body: JSON.stringify({ source_workflow_id: sourceWorkflowId, step_index: stepIndex }),
  });
}

/** 已配置的 Workflow 列表（定义，非运行实例） */
export async function listWorkflowConfigs() {
  return request('/config/workflows');
}

/** 获取某个 workflow 类型的完整配置（steps、params、result） */
export async function getWorkflowConfig(workflowType) {
  return request(`/config/workflows/${encodeURIComponent(workflowType)}`);
}

/** 所有 tools 列表（名称、描述、参数、用法） */
export async function getTools() {
  return request('/tools');
}

/** 计算引擎：所有计算因子列表（id、name、description、params_schema、category） */
export async function getComputeFactors() {
  return request('/compute/factors');
}

/** 下载流程步骤与结果 JSON */
export function getExportStepsUrl(workflowId) {
  return `${API_BASE}/workflows/${workflowId}/export`;
}

/** 下载流程产出的 ZIP（流程完成后可用） */
export function getDownloadZipUrl(workflowId) {
  return `${API_BASE}/workflows/${workflowId}/download`;
}

/** 列出流程步骤产出的文件（PDF、ZIP 等），用于详情页「查看」链接 */
export async function getWorkflowArtifacts(workflowId) {
  return request(`/workflows/${workflowId}/artifacts`);
}

/** 查看/下载步骤产出文件的 URL（path 为绝对路径，需 encodeURIComponent） */
export function getWorkflowFileUrl(workflowId, filePath) {
  return `${API_BASE}/workflows/${workflowId}/file?path=${encodeURIComponent(filePath)}`;
}

/** 获取 OpenAPI 文档（用于 API 列表页） */
export async function getOpenApiSchema() {
  const url = `${API_BASE.replace(/\/$/, '')}/openapi.json`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(res.statusText || 'Failed to load API schema');
  return res.json();
}
