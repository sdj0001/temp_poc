import { useState, useEffect, useRef } from 'react'
import Box from '@mui/material/Box'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'
import { listWorkflows, getWorkflow, startWorkflow, startWorkflowFromStep, getConfigDefaults, getTools, getWorkflowArtifacts, getWorkflowFileUrl, cleanupWorkflows, listWorkflowConfigs, getWorkflowConfig, getOpenApiSchema, prepareStart, createRun, uploadStagingFile, uploadStepFile, getStepDirFiles, getStepFileUrl, getStepLogs, getStepLogUrl, signalReview } from './api'
import ComputePage from './compute/ComputePage'
import { useToolUI } from './tools/registry'
import { getStepInputOutputDisplay } from './stepDetail/stepDisplayModel'
import { StepInputOutputView } from './stepDetail/StepInputOutputView'
import { useStepOperationUI } from './stepDetail/stepOperationUIRegistry'
import Collapse from '@mui/material/Collapse'
import Button from '@mui/material/Button'
import './App.css'

/** 步骤类型 → 中文标签（左侧步骤列表与配置页共用） */
const STEP_TYPE_LABELS = {
  upload: '上传文件',
  list_excel_files: '列出 Excel',
  read_excel_cell_b3: '读取 B3',
  rename_files_by_fund_name: '按基金名重命名',
  excel_to_pdf: 'Excel 转 PDF',
  zip_folder: '打包 ZIP',
  transaction_summary_compute: '交易统计（按年/季/月/日汇总）',
  send_approval_notification: '发送审核通知',
  signal: '等待审核',
  approval: '待用户批准',
}

/** 步骤在左侧列表中的显示名称：优先中文标签，否则用后端返回的 name 或 step_id */
function getStepDisplayName(step) {
  if (!step) return ''
  const id = step.step_id ?? step.activity_id ?? step.name ?? ''
  const name = step.name ?? ''
  return STEP_TYPE_LABELS[id] ?? STEP_TYPE_LABELS[name] ?? (name || id || '—')
}

/** 将 ISO 时间字符串格式化为本地可读：YYYY-MM-DD HH:mm */
function formatTime(isoStr) {
  if (!isoStr) return ''
  try {
    const d = new Date(isoStr)
    if (Number.isNaN(d.getTime())) return isoStr
    const y = d.getFullYear()
    const m = String(d.getMonth() + 1).padStart(2, '0')
    const day = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const min = String(d.getMinutes()).padStart(2, '0')
    return `${y}-${m}-${day} ${h}:${min}`
  } catch {
    return isoStr
  }
}

function downloadJson(text, filename) {
  const blob = new Blob([text], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function JsonBlock({ label, value, downloadFilename }) {
  const text = value != null ? JSON.stringify(value, null, 2) : ''
  const copy = () => {
    if (text) navigator.clipboard.writeText(text).then(() => setCopied(true), () => {})
  }
  const [copied, setCopied] = useState(false)
  const onCopy = () => { copy(); setTimeout(() => setCopied(false), 1500) }
  const onDownload = () => { if (text && downloadFilename) downloadJson(text, downloadFilename) }
  return (
    <div className="json-block">
      <div className="json-block-head">
        <strong>{label}</strong>
        {text && (
          <span className="json-block-actions">
            <button type="button" className="btn-copy" onClick={onCopy}>
              {copied ? '已复制' : '复制'}
            </button>
            {downloadFilename && (
              <button type="button" className="btn-download-block" onClick={onDownload}>
                下载
              </button>
            )}
          </span>
        )}
      </div>
      {text ? <pre>{text}</pre> : <span className="muted">—</span>}
    </div>
  )
}

/** 拒绝审核的弹框（与 ApprovalUI 内逻辑一致，用于步骤详情内嵌审核时） */
function RejectModalStepDetail({ open, onClose, onSubmit, signalling }) {
  const [comments, setComments] = useState('')
  const handleSubmit = () => {
    onSubmit(null, comments)
    setComments('')
    onClose()
  }
  if (!open) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-content reject-modal" onClick={(e) => e.stopPropagation()}>
        <h3>拒绝并结束</h3>
        <p className="reject-modal-hint">结束本流程后，将不再执行后续步骤。若要从某一步重新执行，请关闭此框，在左侧选中该步骤，在右侧详情面板操作区点击「从此步骤重新执行」。</p>
        <div className="modal-comments">
          <label>备注（可选）</label>
          <textarea value={comments} onChange={(e) => setComments(e.target.value)} placeholder="拒绝原因或说明" rows={3} />
        </div>
        <div className="modal-actions">
          <button type="button" onClick={onClose}>取消</button>
          <button type="button" className="primary reject" onClick={handleSubmit} disabled={signalling}>
            {signalling ? '提交中...' : '拒绝并结束'}
          </button>
        </div>
      </div>
    </div>
  )
}

/** Step id / activity name -> display name for rollback step dropdown、审核历史等 */
const STEP_NAME_LABELS = {
  upload: '上传文件',
  list_excel_files: '列出 Excel 文件',
  read_excel_cell_b3: '读取 B3（基金名）',
  read_fund_name: '读取 B3（基金名）',
  rename_files_by_fund_name: '按基金名重命名',
  rename_by_fund: '按基金名重命名',
  excel_to_pdf: 'Excel 转 PDF',
  zip_folder: '打包 ZIP',
  transaction_summary_compute: '交易统计（按年/季/月/日汇总）',
  send_notify: '发送审核通知',
  approval: '待用户批准',
}

/** Tab 索引：数据 | 文件 | 日志（操作区在标题下、Tab 上方） */
const STEP_TAB_DATA = 0
const STEP_TAB_FILES = 1
const STEP_TAB_LOGS = 2

/** Renders the detail body for a single step: 操作区由 useStepOperationUI 唤起，下方为 数据/文件/日志 Tabs. */
function StepDetailContent({ step, workflowId, runId, artifactFiles, isApprovalStep, approvalResult, onReplayFromStep, signalling, workflowData, onSignalSent, running }) {
  const [tabIndex, setTabIndex] = useState(STEP_TAB_DATA)
  const [showRawJson, setShowRawJson] = useState(false)
  const [operationError, setOperationError] = useState(null)
  const [stepDirFiles, setStepDirFiles] = useState({ input: [], output: [] })
  const [stepLogs, setStepLogs] = useState([])
  const stepId = step?.activity_id ?? step?.step_id ?? step?.name

  const operationUI = useStepOperationUI(step, {
    workflowId,
    runId,
    workflowData,
    waitingFor: workflowData?.waiting_for,
    isApprovalStep,
    running: Boolean(running),
    onReplayFromStep,
    signalling,
    onError: setOperationError,
    onSignalSent,
  })

  useEffect(() => {
    if (!workflowId || !runId || stepId == null || String(stepId) === '') {
      setStepDirFiles({ input: [], output: [] })
      setStepLogs([])
      return
    }
    getStepDirFiles(workflowId, runId, String(stepId))
      .then((res) => setStepDirFiles({ input: res.input || [], output: res.output || [] }))
      .catch(() => setStepDirFiles({ input: [], output: [] }))
    getStepLogs(workflowId, runId, String(stepId))
      .then((res) => setStepLogs(res.logs || []))
      .catch(() => setStepLogs([]))
  }, [workflowId, runId, stepId])

  const files = artifactFiles || []
  const inputFiles = stepDirFiles.input || []
  const outputFiles = stepDirFiles.output || []
  const hasDirFiles = inputFiles.length > 0 || outputFiles.length > 0
  const hasLogs = stepLogs.length > 0 && workflowId && runId && stepId != null

  const tabLabels = ['数据', '文件', '日志']
  const tabCounts = [
    null,
    (hasDirFiles ? inputFiles.length + outputFiles.length : 0) + files.length,
    hasLogs ? stepLogs.length : 0,
  ]

  // 操作面板收起状态：平台能力。状态不可操作时默认收起，可手动展开后看到 cover
  const actionable = operationUI?.actionable ?? false
  const [operationPanelCollapsed, setOperationPanelCollapsed] = useState(true)
  useEffect(() => {
    if (actionable) setOperationPanelCollapsed(false)
  }, [actionable])

  return (
    <Paper elevation={0} sx={{ overflow: 'hidden', bgcolor: 'background.paper' }}>
      {/* 操作区：平台提供收起/展开；状态不符时展开后显示 cover，不交给 tool 做 disable */}
      {operationUI && (() => {
        const { Component, props: opProps, title } = operationUI
        return (
          <Box sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'rgba(26, 115, 232, 0.06)' }}>
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                py: 1,
                px: 2,
                cursor: 'pointer',
                userSelect: 'none',
              }}
              onClick={() => setOperationPanelCollapsed((c) => !c)}
              role="button"
              aria-expanded={!operationPanelCollapsed}
            >
              <Typography component="h3" variant="subtitle1" sx={{ fontWeight: 600, m: 0 }}>
                {title}
              </Typography>
              <Typography component="span" sx={{ fontSize: '1rem', color: 'text.secondary' }}>
                {operationPanelCollapsed ? '▶' : '▼'}
              </Typography>
            </Box>
            {!operationPanelCollapsed && (
              <Box sx={{ position: 'relative', px: 2, pb: 2 }}>
                {operationError && <p className="error">{operationError}</p>}
                <Box sx={{ position: 'relative' }}>
                  <Component {...opProps} />
                  {!actionable && (
                    <div className="step-operation-cover" aria-hidden="true">
                      <span className="step-operation-cover-text">当前流程状态不允许此操作，请等待流程执行到本步骤后再操作。</span>
                    </div>
                  )}
                </Box>
              </Box>
            )}
          </Box>
        )
      })()}
      <Tabs
        value={tabIndex}
        onChange={(_, v) => setTabIndex(v)}
        variant="fullWidth"
        sx={{ borderBottom: 1, borderColor: 'divider', minHeight: 48 }}
      >
        {tabLabels.map((label, i) => (
          <Tab
            key={label}
            label={tabCounts[i] != null && tabCounts[i] > 0 ? `${label} (${tabCounts[i]})` : label}
            id={`step-tab-${i}`}
            aria-controls={`step-tabpanel-${i}`}
          />
        ))}
      </Tabs>
      <Box sx={{ p: 2 }} role="tabpanel" id="step-tabpanel-0" aria-labelledby="step-tab-0" hidden={tabIndex !== STEP_TAB_DATA}>
        {(() => {
          const display = getStepInputOutputDisplay(step, {
            stepDirFiles: { input: inputFiles, output: outputFiles },
            artifactFiles: files,
            workflowId,
            runId,
            getStepFileUrl,
            getWorkflowFileUrl,
            approvalResult,
          })
          return (
            <>
              <StepInputOutputView inputSummary={display.inputSummary} outputSummary={display.outputSummary} />
              <Button size="small" onClick={() => setShowRawJson((v) => !v)} sx={{ mt: 1 }}>
                {showRawJson ? '收起' : '展开'}原始 JSON
              </Button>
              <Collapse in={showRawJson}>
                <div className="step-standard-data" style={{ marginTop: 8 }}>
                  <JsonBlock
                    label="输入（原始）"
                    value={step.input}
                    downloadFilename={step.input != null ? `step-${String(step.step_id ?? step.name).replace(/[/\\?*:"]/g, '-')}-input.json` : undefined}
                  />
                  <JsonBlock
                    label="输出（原始）"
                    value={step.output}
                    downloadFilename={step.output != null ? `step-${String(step.step_id ?? step.name).replace(/[/\\?*:"]/g, '-')}-output.json` : undefined}
                  />
                </div>
              </Collapse>
            </>
          )
        })()}
      </Box>
      <Box sx={{ p: 2 }} role="tabpanel" id="step-tabpanel-1" aria-labelledby="step-tab-1" hidden={tabIndex !== STEP_TAB_FILES}>
        {hasDirFiles && workflowId && runId && stepId != null && (
          <div className="step-dir-files">
            {inputFiles.length > 0 && (
              <div className="step-dir-files-section">
                <Typography variant="subtitle2" color="text.secondary" sx={{ mb: 0.5 }}>Input 目录文件</Typography>
                <ul style={{ margin: 0, paddingLeft: '1.25rem' }}>
                  {inputFiles.map((f, i) => (
                    <li key={i}>
                      <a href={getStepFileUrl(workflowId, runId, String(stepId), 'input', f.name)} target="_blank" rel="noopener noreferrer">📄 {f.name}</a>
                      {' '}
                      <a href={getStepFileUrl(workflowId, runId, String(stepId), 'input', f.name)} download={f.name}>下载</a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {outputFiles.length > 0 && (
              <div className="step-dir-files-section">
                <Typography variant="subtitle2" color="text.secondary" sx={{ mb: 0.5 }}>Output 目录文件</Typography>
                <ul style={{ margin: 0, paddingLeft: '1.25rem' }}>
                  {outputFiles.map((f, i) => (
                    <li key={i}>
                      <a href={getStepFileUrl(workflowId, runId, String(stepId), 'output', f.name)} target="_blank" rel="noopener noreferrer">📄 {f.name}</a>
                      {' '}
                      <a href={getStepFileUrl(workflowId, runId, String(stepId), 'output', f.name)} download={f.name}>下载</a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
        {files.length > 0 && workflowId && (
          <div className="step-artifacts step-artifacts-top">
            <Typography variant="subtitle2" color="text.secondary" sx={{ mb: 0.5 }}>产出文件</Typography>
            <ul style={{ margin: 0, paddingLeft: '1.25rem' }}>
              {files.map((f, i) => (
                <li key={i}>
                  {f.exists !== false ? (
                    <>
                      <a href={getWorkflowFileUrl(workflowId, f.path)} target="_blank" rel="noopener noreferrer">
                        {f.type === 'zip' ? '📦 ' : '📄 '}{f.name}
                      </a>
                      {' '}
                      <a href={getWorkflowFileUrl(workflowId, f.path)} download={f.name}>下载</a>
                    </>
                  ) : (
                    <span className="artifact-missing">
                      {f.type === 'zip' ? '📦 ' : '📄 '}{f.name}
                      <em>（文件已不存在，可能已被后续步骤重命名或移动）</em>
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {!hasDirFiles && files.length === 0 && (
          <Typography variant="body2" color="text.secondary">暂无文件</Typography>
        )}
      </Box>
      <Box sx={{ p: 2 }} role="tabpanel" id="step-tabpanel-2" aria-labelledby="step-tab-2" hidden={tabIndex !== STEP_TAB_LOGS}>
        {hasLogs ? (
          <ul style={{ margin: 0, paddingLeft: '1.25rem' }}>
            {stepLogs.map((log, i) => (
              <li key={i}>
                <a href={getStepLogUrl(workflowId, runId, String(stepId), log.name)} target="_blank" rel="noopener noreferrer">📋 {log.name}</a>
              </li>
            ))}
          </ul>
        ) : (
          <Typography variant="body2" color="text.secondary">暂无日志</Typography>
        )}
      </Box>
    </Paper>
  )
}

/** Fallback rollback step ids when API/config do not provide (e.g. legacy runs). */
const DEFAULT_ROLLBACK_STEP_IDS = ['upload', 'list_excel_files', 'read_excel_cell_b3', 'rename_files_by_fund_name', 'excel_to_pdf', 'zip_folder']

function WorkflowDetail({ workflowId, onBack, onReplayFromStepStarted }) {
  const [data, setData] = useState(null)
  const [workflowConfig, setWorkflowConfig] = useState(null)
  const [artifacts, setArtifacts] = useState(null)
  const [loading, setLoading] = useState(true)
  const [signalling, setSignalling] = useState(false)
  const [error, setError] = useState(null)
  const [signalSent, setSignalSent] = useState(false)
  const [selectedStepId, setSelectedStepId] = useState(null)
  const [rejectModalOpen, setRejectModalOpen] = useState(false)
  const [reviewComments, setReviewComments] = useState('')

  const toolUI = useToolUI(data)

  // Load workflow config for rollback_step_ids and approval_step_id (configurable per workflow type)
  useEffect(() => {
    const wfType = data?.workflow_type
    if (!wfType) {
      setWorkflowConfig(null)
      return
    }
    getWorkflowConfig(wfType)
      .then(setWorkflowConfig)
      .catch(() => setWorkflowConfig(null))
  }, [data?.workflow_type])

  const load = async (silent = false) => {
    if (!silent) {
      setLoading(true)
      setError(null)
    }
    try {
      const [res, art] = await Promise.all([
        getWorkflow(workflowId),
        getWorkflowArtifacts(workflowId).catch(() => ({ artifacts: [] })),
      ])
      setData(res)
      setArtifacts(art?.artifacts || [])
      return res
    } catch (e) {
      if (!silent) setError(e.message)
      return null
    } finally {
      if (!silent) setLoading(false)
    }
  }

  useEffect(() => {
    load()
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [workflowId])

  // Derive running before early returns so useEffect below is safe when data is null
  const statusDisplay = data ? (data.status || '').replace(/^WorkflowExecutionStatus\./, '') : ''
  const running = statusDisplay === 'RUNNING' || statusDisplay === 'CONTINUED_AS_NEW'

  useEffect(() => {
    if (!running) setSignalSent(false)
  }, [running])

  // Keep selected step in sync when steps load or change (must run before early returns)
  const steps = data?.steps || []
  const stepIds = steps.map((s) => s.step_id)
  useEffect(() => {
    if (steps.length > 0) {
      setSelectedStepId((prev) => (stepIds.includes(prev) ? prev : stepIds[0]))
    }
  }, [data?.steps])

  const statusCompleted = statusDisplay === 'COMPLETED'

  const onToolSignalSent = () => {
    setSignalSent(true)
    setError(null)
  }

  const handleReplayFromStepCompleted = async (stepIndex) => {
    setSignalling(true)
    setError(null)
    try {
      const res = await startWorkflowFromStep(workflowId, stepIndex)
      if (res?.workflow_id && onReplayFromStepStarted) onReplayFromStepStarted(res.workflow_id)
    } catch (e) {
      setError(e.message || String(e))
    } finally {
      setSignalling(false)
    }
  }

  const handleApprovalApprove = async () => {
    setSignalling(true)
    setError(null)
    try {
      await signalReview(workflowId, true, data?.run_id, null, reviewComments)
      onToolSignalSent()
    } catch (e) {
      setError(e.message || String(e))
    } finally {
      setSignalling(false)
    }
  }

  const handleApprovalRejectSubmit = async (resumeFromStep, comments) => {
    setSignalling(true)
    setError(null)
    try {
      await signalReview(workflowId, false, data?.run_id, resumeFromStep, comments)
      setRejectModalOpen(false)
      onToolSignalSent()
    } catch (e) {
      setError(e.message || String(e))
    } finally {
      setSignalling(false)
    }
  }

  if (loading && !data) return <div className="page">加载中...</div>
  if (error && !data) return <div className="page">错误: {error}</div>
  if (!data) return <div className="page"><button type="button" className="back" onClick={onBack}>← 返回列表</button><p>未找到该流程或加载失败。</p></div>

  const statusKey = statusDisplay.toLowerCase()
  const workflowState = data?.workflow_state || {}
  const reviewHistory = data?.review_history || []
  const lastReviewEntry = reviewHistory[reviewHistory.length - 1]
  const inferredWaitingFix = !!(lastReviewEntry?.action === 'review' && lastReviewEntry?.approved === false && lastReviewEntry?.resume_from_step)
  const waitingFix = running && (workflowState.phase === 'waiting_fix' || inferredWaitingFix)
  const rollbackStepIds = (workflowState.rollback_step_ids?.length ? workflowState.rollback_step_ids : null) || workflowConfig?.rollback_step_ids || DEFAULT_ROLLBACK_STEP_IDS
  const approvalStepId = workflowConfig?.approval_step_id ?? 'approval'
  const isApprovalStep = (step) => step && (step.step_id === approvalStepId || step.name === '待用户批准')
  const resumeFromStep = workflowState.resume_from_step || (inferredWaitingFix ? lastReviewEntry?.resume_from_step : null)
  const resumeFromIndex = workflowState.resume_from_index
  // Index in the displayed steps array from which to show 待执行 (use step position in list, not rollback list)
  let pendingFromIndex = -1
  if (waitingFix && (resumeFromStep != null || (typeof resumeFromIndex === 'number' && resumeFromIndex >= 0))) {
    const byName = steps.findIndex((s) => (s.name || s.step_id) === resumeFromStep)
    if (byName >= 0) pendingFromIndex = byName
    else if (typeof resumeFromIndex === 'number' && resumeFromIndex >= 0) pendingFromIndex = resumeFromIndex
    else if (resumeFromStep && Array.isArray(rollbackStepIds)) pendingFromIndex = rollbackStepIds.indexOf(resumeFromStep)
  }

  const effectiveSelected = stepIds.includes(selectedStepId) ? selectedStepId : (stepIds[0] ?? null)
  const selectedStep = steps.find((s) => s.step_id === effectiveSelected)

  return (
    <div className="page workflow-detail-page">
      <button type="button" className="back" onClick={onBack}>← 返回列表</button>
      <h1>流程执行</h1>
      <p><strong>Workflow ID:</strong> {data.workflow_id}</p>
      <p><strong>状态:</strong> <span className={statusKey ? `status-${statusKey}` : ''}>{statusDisplay || data.status}</span></p>
      {data.start_time && <p><strong>开始时间:</strong> {formatTime(data.start_time)}</p>}
      {data.close_time ? <p><strong>结束时间:</strong> {formatTime(data.close_time)}</p> : running && <p><strong>结束时间:</strong> —</p>}
      {data.result && (
        <div className="result-box">
          <strong>结果:</strong>
          <pre>{JSON.stringify(data.result, null, 2)}</pre>
        </div>
      )}
      {toolUI.component && (() => {
        const ToolComponent = toolUI.component
        return (
          <ToolComponent
            {...toolUI.props}
            onError={setError}
            onSignalSent={onToolSignalSent}
          />
        )
      })()}
      {reviewHistory.length > 0 && (
        <div className="review-history-card card">
          <h3>审核 / 回退记录</h3>
          <ul className="review-history-list">
            {reviewHistory.map((entry, i) => (
              <li key={i} className="review-history-item">
                <span className="review-history-action">{entry.action === 'review' ? (entry.approved ? '通过' : '拒绝') : '继续执行'}</span>
                {entry.action === 'review' && entry.resume_from_step && (
                  <span className="review-history-resume">→ 从「{STEP_NAME_LABELS[entry.resume_from_step] || entry.resume_from_step}」重新执行</span>
                )}
                {entry.comments && <span className="review-history-comments">备注：{entry.comments}</span>}
                <span className="review-history-time">{formatTime(entry.timestamp)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {error && <div className="error-box">错误: {error}</div>}
      {signalSent && running && !signalling && (
        <div className="info-box">
          审核信号已发送。若状态仍为运行中，请确认 Worker 已启动并稍候刷新页面。
        </div>
      )}
      <div className="workflow-detail-layout">
        <aside className="workflow-detail-steps">
          <h2>步骤</h2>
          <ul className="workflow-step-list">
            {steps.length ? steps.map((s, i) => {
              const isPendingAfterRollback = pendingFromIndex >= 0 && i >= pendingFromIndex
              const displayStatus = isPendingAfterRollback ? 'PENDING' : s.status
              const statusClass = displayStatus === 'COMPLETED' ? 'ok' : displayStatus === 'FAILED' ? 'fail' : displayStatus === 'PENDING' ? 'pending' : 'running'
              const statusText = isPendingAfterRollback ? '待执行' : (displayStatus === 'COMPLETED' ? '已完成' : displayStatus === 'FAILED' ? '失败' : displayStatus === 'RUNNING' ? '运行中' : displayStatus)
              const isSelected = s.step_id === effectiveSelected
              const displayName = getStepDisplayName(s)
              return (
                <li key={String(s.step_id ?? i)} className="workflow-step-list-item">
                  <button
                    type="button"
                    className={`workflow-step-item ${isSelected ? 'active' : ''}`}
                    onClick={() => setSelectedStepId(s.step_id)}
                  >
                    <span className="step-index">{i + 1}</span>
                    <span className="step-name">{displayName}</span>
                    <span className={`step-status step-status-badge ${statusClass}`} title={displayStatus}>{statusText}</span>
                  </button>
                </li>
              )
            }) : <li className="workflow-step-empty">{running ? '步骤加载中，请稍候…' : '暂无步骤记录'}</li>}
          </ul>
        </aside>
        <main className="workflow-detail-main">
            {selectedStep ? (
            <>
              <Typography component="h2" variant="h6" sx={{ m: 0, py: 1.5, px: 2, borderBottom: 1, borderColor: 'divider', bgcolor: 'background.default' }}>
                {selectedStep.name}
              </Typography>
              <StepDetailContent
                step={selectedStep}
                workflowId={workflowId}
                runId={data.run_id}
                artifactFiles={(() => {
                  const list = artifacts || []
                  const stepFiles = list.find((a) => String(a.step_id) === String(selectedStep.step_id))?.files
                  if (isApprovalStep(selectedStep) && (!stepFiles || stepFiles.length === 0)) {
                    const zipStep = list.find((a) => String(a.step_id) === 'zip_folder')
                    if (zipStep?.files?.length) return zipStep.files
                  }
                  return stepFiles
                })()}
                isApprovalStep={isApprovalStep(selectedStep)}
                approvalResult={(() => {
                  const r = data?.result
                  if (r && typeof r === 'object' && ('rejected' in r || 'ok' in r)) return { approved: !r.rejected }
                  const hist = data?.review_history || []
                  if (hist.length) {
                    const last = hist[hist.length - 1]
                    if (last?.action === 'review') return { approved: !!last.approved }
                  }
                  return null
                })()}
                onReplayFromStep={(() => {
                  if (!statusCompleted) return null
                  const idx = steps.findIndex((s) => s.step_id === effectiveSelected)
                  if (idx < 0 || idx >= rollbackStepIds.length) return null
                  const st = steps[idx]
                  if (!st || isApprovalStep(st) || st?.status !== 'COMPLETED') return null
                  return () => handleReplayFromStepCompleted(idx)
                })()}
                signalling={signalling}
                workflowData={data}
                onSignalSent={onToolSignalSent}
                running={running}
              />
            </>
          ) : (
            <Box sx={{ p: 2 }}>
              <Typography color="text.secondary">请从左侧选择步骤</Typography>
            </Box>
          )}
        </main>
      </div>
      <RejectModalStepDetail
        open={rejectModalOpen}
        onClose={() => setRejectModalOpen(false)}
        onSubmit={handleApprovalRejectSubmit}
        signalling={signalling}
      />
    </div>
  )
}

function ToolsPage({ onBack }) {
  const [tools, setTools] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [openId, setOpenId] = useState(null)

  useEffect(() => {
    getTools()
      .then((d) => {
        setTools(Array.isArray(d.tools) ? d.tools : [])
        setError(null)
      })
      .catch((e) => {
        setError(e.message || '请求失败')
        setTools([])
      })
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="page">加载中...</div>
  if (error) {
    return (
      <div className="page">
        <button type="button" className="back" onClick={onBack}>← 返回</button>
        <h1>Tools</h1>
        <p className="error">错误: {error}</p>
        <p className="tool-error-hint">请确认后端已启动（uvicorn），且从 temporal 目录设置 PYTHONPATH 后启动。若刚更新代码，请重启后端。</p>
      </div>
    )
  }

  const byCategory = tools.reduce((acc, t) => {
    const cat = t.category || '其他'
    if (!acc[cat]) acc[cat] = []
    acc[cat].push(t)
    return acc
  }, {})
  const categoryOrder = ['文件', 'Excel', '其他']

  return (
    <div className="page">
      <button type="button" className="back" onClick={onBack}>← 返回</button>
      <h1>Tools</h1>
      <p className="tools-intro">
        可复用操作单元，可不断添加、被 workflow 与 activities 复用。当前包含：复制目录、列出 Excel、读取单元格、按名重命名、<strong>Excel 转 PDF</strong>、打包 ZIP 等。
      </p>
      <div className="tools-list">
        {tools.length === 0 ? (
          <p>暂无 tools</p>
        ) : (
          categoryOrder.concat(Object.keys(byCategory).filter((c) => !categoryOrder.includes(c))).map((cat) => {
            const list = byCategory[cat]
            if (!list || list.length === 0) return null
            return (
              <div key={cat} className="tool-category-group">
                <h3 className="tool-category-title">{cat}</h3>
                {list.map((t) => (
                  <div key={t.id} className="tool-card">
                    <div
                      className="tool-card-header"
                      onClick={() => setOpenId(openId === t.id ? null : t.id)}
                    >
                      <span className="tool-id">{t.id}</span>
                      <span className="tool-name">{t.name}</span>
                      {t.id === 'excel_to_pdf' && <span className="tool-badge">Excel→PDF</span>}
                      <span className="tool-category">{t.category || '其他'}</span>
                    </div>
                    {openId === t.id && (
                      <div className="tool-card-body">
                        <p className="tool-desc">{t.description}</p>
                        <h4>参数</h4>
                        <ul className="tool-params">
                          {(t.params || []).map((p) => (
                            <li key={p.name}>
                              <code>{p.name}</code>
                              <span className="param-type">{p.type}</span>
                              {p.required && <span className="param-required">必填</span>}
                              {p.description && <span> — {p.description}</span>}
                            </li>
                          ))}
                        </ul>
                        {t.usage && (
                          <>
                            <h4>用法</h4>
                            <p className="tool-usage">{t.usage}</p>
                          </>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}

/** 全局布局：顶栏导航 + 主内容区 */
function Layout({ currentView, onNavigate, children }) {
  return (
    <div className="app-layout">
      <header className="app-header">
        <div className="app-brand">
          <span className="app-logo">◇</span>
          <span className="app-title">AutoFabric</span>
        </div>
        <nav className="app-nav">
          <button
            type="button"
            className={currentView === 'workflows' || currentView === 'workflow-config-detail' ? 'active' : ''}
            onClick={() => onNavigate('workflows')}
          >
            流程配置
          </button>
          <button
            type="button"
            className={currentView === 'list' || currentView === 'detail' || currentView === 'start' ? 'active' : ''}
            onClick={() => onNavigate('list')}
          >
            运行记录
          </button>
          <button
            type="button"
            className={currentView === 'tools' ? 'active' : ''}
            onClick={() => onNavigate('tools')}
          >
            Tools
          </button>
          <button
            type="button"
            className={currentView === 'compute' ? 'active' : ''}
            onClick={() => onNavigate('compute')}
          >
            计算引擎
          </button>
          <button
            type="button"
            className={currentView === 'api' ? 'active' : ''}
            onClick={() => onNavigate('api')}
          >
            API
          </button>
        </nav>
      </header>
      <main className="app-main">{children}</main>
    </div>
  )
}

/** 流程配置列表页：已配置的 Workflow 定义（非运行实例） */
function WorkflowsPage({ onSelectConfig, onOpenRuns }) {
  const [list, setList] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    listWorkflowConfigs()
      .then((res) => setList(res.workflows || []))
      .catch((e) => {
        setError(e.message || '加载失败')
        setList([])
      })
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="page workflows-page">
      <h1>流程配置</h1>
      <p className="page-desc">已配置的 Workflow 定义。运行实例请在「运行记录」中查看。</p>
      {error && <div className="error-box">错误: {error}</div>}
      {loading ? (
        <p className="loading-hint">加载中…</p>
      ) : list.length === 0 ? (
        <p className="empty-hint">暂无流程配置（请在 config 目录添加带 steps 的 JSON）。</p>
      ) : (
        <div className="workflow-config-cards">
          {list.map((w) => (
            <div key={w.workflow_type} className="workflow-config-card card">
              <div className="workflow-config-card-head">
                <h2 className="workflow-config-title">{w.workflow_type}</h2>
                <span className="workflow-config-steps-badge">{w.steps_count} 步</span>
              </div>
              {w.description && <p className="workflow-config-desc">{w.description}</p>}
              <div className="workflow-config-card-meta">
                <span className="workflow-config-meta-item">ZIP 需密码: {w.params?.zip_require_password === true ? '是' : '否'}</span>
              </div>
              <div className="workflow-config-card-actions">
                <button type="button" className="primary" onClick={() => onSelectConfig(w.workflow_type)}>
                  查看步骤与配置
                </button>
                {onOpenRuns && (
                  <button type="button" className="secondary" onClick={() => onOpenRuns(w.workflow_type)}>
                    查看运行记录
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

const WORKFLOW_CONFIG_TAB_OVERVIEW = 0
const WORKFLOW_CONFIG_TAB_RAW = 1

/** 单个流程配置详情：配置摘要、步骤与参数 + 配置原文 Tab */
function WorkflowConfigDetailPage({ workflowType, onBack, onOpenRuns }) {
  const [config, setConfig] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [configTab, setConfigTab] = useState(WORKFLOW_CONFIG_TAB_OVERVIEW)

  useEffect(() => {
    setLoading(true)
    setError(null)
    getWorkflowConfig(workflowType)
      .then(setConfig)
      .catch((e) => {
        setError(e.message || '加载失败')
        setConfig(null)
      })
      .finally(() => setLoading(false))
  }, [workflowType])

  if (loading) return <div className="page"><p className="loading-hint">加载中…</p></div>
  if (error) return <div className="page"><button type="button" className="back" onClick={onBack}>← 返回</button><div className="error-box">错误: {error}</div></div>
  if (!config) return null

  const steps = config.steps || []
  const params = config.params || {}
  const result = config.result || {}
  const zipRequirePassword = params.zip_require_password === true
  const expectedCount = params.expected_file_count != null ? params.expected_file_count : '-'
  const fundNameCell = params.fund_name_cell || '-'

  return (
    <div className="page workflow-config-detail-page">
      <button type="button" className="back" onClick={onBack}>← 返回流程配置</button>
      <div className="workflow-config-detail-head">
        <h1>{workflowType}</h1>
        {onOpenRuns && (
          <button type="button" className="link-button primary" onClick={() => onOpenRuns(workflowType)}>
            查看运行记录 (Runs)
          </button>
        )}
      </div>
      {config.description && <p className="page-desc">{config.description}</p>}

      <section className="config-section config-summary">
        <h2>配置摘要</h2>
        <ul className="config-summary-list">
          <li><span className="config-summary-label">ZIP 需密码</span><span className="config-summary-value">{zipRequirePassword ? '是' : '否'}</span></li>
          <li><span className="config-summary-label">期望文件数</span><span className="config-summary-value">{String(expectedCount)}</span></li>
          <li><span className="config-summary-label">基金名单元格</span><span className="config-summary-value">{String(fundNameCell)}</span></li>
          <li><span className="config-summary-label">步骤数</span><span className="config-summary-value">{steps.length}</span></li>
        </ul>
      </section>

      <Tabs value={configTab} onChange={(_, v) => setConfigTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }}>
        <Tab label="步骤与参数" id="workflow-config-tab-overview" aria-controls="workflow-config-panel-overview" />
        <Tab label="配置原文 (JSON)" id="workflow-config-tab-raw" aria-controls="workflow-config-panel-raw" />
      </Tabs>

      {configTab === WORKFLOW_CONFIG_TAB_OVERVIEW && (
        <div id="workflow-config-panel-overview" role="tabpanel">
          <section className="config-section">
            <h2>步骤</h2>
            <ol className="config-steps-list">
              {steps.map((s, i) => (
                <li key={s.id || i} className="config-step-item">
                  <span className="config-step-ordinal">{i + 1}</span>
                  <span className="config-step-id">{s.id || s.type}</span>
                  <span className="config-step-type">{STEP_TYPE_LABELS[s.type] || s.type}</span>
                  {s.type === 'signal' && s.signal && <span className="config-step-extra">→ {s.signal}</span>}
                </li>
              ))}
            </ol>
          </section>
          {Object.keys(params).length > 0 && (
            <section className="config-section">
              <h2>默认参数</h2>
              <pre className="config-json">{JSON.stringify(params, null, 2)}</pre>
            </section>
          )}
          {Object.keys(result).length > 0 && (
            <section className="config-section">
              <h2>结果模板</h2>
              <pre className="config-json">{JSON.stringify(result, null, 2)}</pre>
            </section>
          )}
        </div>
      )}

      {configTab === WORKFLOW_CONFIG_TAB_RAW && (
        <div id="workflow-config-panel-raw" role="tabpanel">
          <section className="config-section">
            <p className="page-desc">当前流程的完整配置（含后端补充的 rollback_step_ids 等），对应 config/{workflowType}.json 结构。</p>
            <pre className="config-json config-raw-json">{JSON.stringify(config, null, 2)}</pre>
          </section>
        </div>
      )}
    </div>
  )
}

/** API 文档页：从 OpenAPI schema 展示所有后端接口 */
function ApiPage() {
  const [schema, setSchema] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    getOpenApiSchema()
      .then(setSchema)
      .catch((e) => {
        setError(e.message || '加载失败')
        setSchema(null)
      })
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="page api-page"><p className="loading-hint">加载中…</p></div>
  if (error) return <div className="page api-page"><h1>API 文档</h1><div className="error-box">错误: {error}</div><p className="api-page-hint">请确认后端已启动，且 CORS / 代理允许访问 openapi.json。</p></div>

  const paths = schema.paths || {}
  const entries = []
  Object.keys(paths).sort().forEach((path) => {
    const ops = paths[path]
    Object.keys(ops).forEach((method) => {
      if (['get', 'post', 'put', 'patch', 'delete', 'head', 'options'].includes(method.toLowerCase())) {
        const op = ops[method]
        entries.push({
          method: method.toUpperCase(),
          path,
          summary: op.summary || op.operationId || '',
          description: op.description || '',
          tags: op.tags || [],
        })
      }
    })
  })

  const info = schema.info || {}
  return (
    <div className="page api-page">
      <h1>API 文档</h1>
      <p className="page-desc">
        {info.title && <strong>{info.title}</strong>}
        {info.version && <span className="api-version"> v{info.version}</span>}
        {info.description && <span> — {info.description}</span>}
      </p>
      <p className="api-page-hint">以下为当前后端暴露的全部接口，来源于 OpenAPI 规范。</p>
      <div className="api-list-wrap">
        <table className="api-table">
          <thead>
            <tr>
              <th>方法</th>
              <th>路径</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e, i) => (
              <tr key={i}>
                <td><span className={`api-method api-method-${e.method.toLowerCase()}`}>{e.method}</span></td>
                <td><code className="api-path">{e.path}</code></td>
                <td>{e.summary || e.description || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {entries.length === 0 && <p className="empty-hint">未解析到任何接口。</p>}
    </div>
  )
}

function defaultRunName(workflowType = 'fund_package') {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  const h = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return `${workflowType || 'fund_package'}_${y}-${m}-${day}_${h}${min}`
}

function StartForm({ onStarted, onCancel }) {
  const [workflowConfigs, setWorkflowConfigs] = useState([])
  const [workflowType, setWorkflowType] = useState('')
  const [runName, setRunName] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    listWorkflowConfigs()
      .then((r) => {
        const list = r.workflows || []
        setWorkflowConfigs(list)
        if (list.length > 0 && !workflowType) setWorkflowType(list[0].workflow_type)
      })
      .catch(() => setWorkflowConfigs([]))
  }, [])

  useEffect(() => {
    if (workflowType) setRunName(defaultRunName(workflowType))
  }, [workflowType])

  const submitCreateRun = async (e) => {
    e.preventDefault()
    if (!workflowType) {
      setError('请先选择流程定义')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const res = await createRun(runName || defaultRunName(workflowType), workflowType)
      onStarted(res.workflow_id)
    } catch (e) {
      setError(e.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="page form-page">
      <button type="button" className="back" onClick={onCancel}>← 返回</button>
      <h1>创建 Run</h1>
      <p className="page-desc">先选择流程定义，创建后进入 run 详情页，在「上传文件」步骤上传文件，然后点击「开始执行」。</p>
      <form onSubmit={submitCreateRun}>
        <label>
          流程定义 <span className="required">*</span>
          <select
            value={workflowType}
            onChange={(e) => setWorkflowType(e.target.value)}
            required
          >
            <option value="">请选择</option>
            {workflowConfigs.map((w) => (
              <option key={w.workflow_type} value={w.workflow_type} title={w.description || ''}>
                {w.workflow_type}
              </option>
            ))}
          </select>
          {workflowConfigs.length === 0 && <span className="hint">加载中…</span>}
        </label>
        <label>
          本次运行名称（默认：流程名 + 日期）:
          <input
            value={runName}
            onChange={(e) => setRunName(e.target.value)}
            placeholder={workflowType ? defaultRunName(workflowType) : ''}
          />
        </label>
        {error && <p className="error">{error}</p>}
        <div className="form-actions">
          <button type="submit" disabled={submitting || !workflowType}>{submitting ? '创建中...' : '创建 run'}</button>
        </div>
      </form>
    </div>
  )
}

function App() {
  const [view, setView] = useState('list') // workflows | workflow-config-detail | list | detail | start | tools
  const [selectedWorkflowType, setSelectedWorkflowType] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [workflows, setWorkflows] = useState([])
  const [loading, setLoading] = useState(true)
  const [cleanupLoading, setCleanupLoading] = useState(false)
  const [cleanupMessage, setCleanupMessage] = useState(null)
  const [runListFilterWorkflowType, setRunListFilterWorkflowType] = useState(null) // null = 全部
  const [workflowConfigTypes, setWorkflowConfigTypes] = useState([]) // for run list filter dropdown

  const navigate = (v) => {
    setView(v)
    if (v === 'list') setSelectedId(null)
    if (v === 'workflows') setSelectedWorkflowType(null)
  }

  const openRunListWithFilter = (workflowType) => {
    setRunListFilterWorkflowType(workflowType || null)
    setView('list')
  }

  const loadList = async () => {
    setLoading(true)
    try {
      const res = await listWorkflows()
      setWorkflows(res.workflows || [])
    } catch (e) {
      setWorkflows([])
    } finally {
      setLoading(false)
    }
  }

  const handleCleanup = async () => {
    if (cleanupLoading) return
    setCleanupLoading(true)
    setCleanupMessage(null)
    try {
      const res = await cleanupWorkflows()
      const n = res.deleted_count ?? 0
      setCleanupMessage(n > 0 ? `已删除 ${n} 条旧流程，保留最近 2 条已完成。` : '无需清理：已完成流程 ≤ 2 条。')
      await loadList()
    } catch (e) {
      setCleanupMessage('清理失败：' + (e.message || String(e)))
    } finally {
      setCleanupLoading(false)
    }
  }

  useEffect(() => {
    if (view === 'list') {
      loadList()
      listWorkflowConfigs().then((r) => setWorkflowConfigTypes((r.workflows || []).map((w) => w.workflow_type))).catch(() => setWorkflowConfigTypes([]))
    }
  }, [view])

  // 支持邮件链接直接打开详情页：#/workflow/{workflow_id}
  useEffect(() => {
    const hash = window.location.hash
    const m = hash && hash.match(/^#\/workflow\/([^/]+)$/)
    if (m && m[1]) {
      setSelectedId(m[1])
      setView('detail')
    }
  }, [])

  const renderContent = () => {
    if (view === 'workflows') {
      return (
        <WorkflowsPage
          onSelectConfig={(type) => { setSelectedWorkflowType(type); setView('workflow-config-detail') }}
          onOpenRuns={openRunListWithFilter}
        />
      )
    }
    if (view === 'workflow-config-detail' && selectedWorkflowType) {
      return (
        <WorkflowConfigDetailPage
          workflowType={selectedWorkflowType}
          onBack={() => navigate('workflows')}
          onOpenRuns={openRunListWithFilter}
        />
      )
    }
    if (view === 'api') {
      return <ApiPage />
    }
    if (view === 'compute') {
      return <ComputePage onBack={() => navigate('list')} />
    }
    if (view === 'tools') {
      return <ToolsPage onBack={() => navigate('list')} />
    }
    if (view === 'start') {
      return (
        <StartForm
          onStarted={(id) => {
            setSelectedId(id)
            setView('detail')
            window.location.hash = `#/workflow/${id}`
          }}
          onCancel={() => navigate('list')}
        />
      )
    }
    if (view === 'detail' && selectedId) {
      return (
        <WorkflowDetail
          workflowId={selectedId}
          onBack={() => {
            setSelectedId(null)
            setView('list')
            window.location.hash = ''
          }}
          onReplayFromStepStarted={(newWorkflowId) => {
            setSelectedId(newWorkflowId)
            setView('detail')
            window.location.hash = `#/workflow/${newWorkflowId}`
          }}
        />
      )
    }
    const filteredWorkflows = runListFilterWorkflowType
      ? workflows.filter((w) => (w.workflow_type || '') === runListFilterWorkflowType)
      : workflows

    return (
      <div className="page runs-page">
        <h1>运行记录</h1>
        <p className="page-desc">流程运行实例列表。启动新流程或查看某次执行的步骤与状态。</p>
        <nav className="nav-actions">
          <button type="button" className="primary" onClick={() => setView('start')}>启动新流程</button>
          <button type="button" onClick={handleCleanup} disabled={cleanupLoading}>
            {cleanupLoading ? '清理中...' : '清理旧流程'}
          </button>
          <label className="runs-filter-label">
            按流程定义:
            <select
              className="runs-filter-select"
              value={runListFilterWorkflowType || ''}
              onChange={(e) => setRunListFilterWorkflowType(e.target.value || null)}
            >
              <option value="">全部</option>
              {workflowConfigTypes.map((wfType) => (
                <option key={wfType} value={wfType}>{wfType}</option>
              ))}
            </select>
          </label>
        </nav>
        {cleanupMessage && <p className="cleanup-message">{cleanupMessage}</p>}
        {runListFilterWorkflowType && (
          <p className="runs-filter-hint">当前筛选: {runListFilterWorkflowType}（共 {filteredWorkflows.length} 条）</p>
        )}
        {loading ? <p className="loading-hint">加载列表…</p> : (
          <div className="workflow-list">
            {filteredWorkflows.length === 0 ? (
              <p className="empty-hint">
                {workflows.length === 0 ? '暂无流程执行记录' : `该流程定义下暂无运行记录（共 ${workflows.length} 条其他记录）`}
              </p>
            ) : (
              <ul>
                {filteredWorkflows.map((w) => (
                  <li key={w.workflow_id}>
                    <button
                      type="button"
                      className="link"
                      onClick={() => {
                        setSelectedId(w.workflow_id)
                        setView('detail')
                        window.location.hash = `#/workflow/${w.workflow_id}`
                      }}
                    >
                      {w.workflow_id}
                    </button>
                    {w.workflow_type && <span className="workflow-type-badge">{w.workflow_type}</span>}
                    <span className={`status-${(w.status || '').toLowerCase()}`}>{w.status}</span>
                    {w.start_time && <span className="workflow-time">{formatTime(w.start_time)}</span>}
                    {w.close_time && <span className="workflow-time workflow-time-close">～{formatTime(w.close_time)}</span>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    )
  }

  return (
    <Layout currentView={view} onNavigate={navigate}>
      {renderContent()}
    </Layout>
  )
}

export default App
