/**
 * 步骤操作 UI 注册：由 hook 根据当前 step + 流程上下文决定展示哪个 tool 的操作组件。
 * 框架只负责渲染 hook 返回的组件，不按 tool 写分支；各 tool 在此注册自己的操作界面。
 */
import UploadConfirm from '../tools/upload_confirm/UploadConfirm'
import ZipPasswordForm from '../tools/zip_password/ZipPasswordForm'
import ApprovalUI from '../tools/approval/ApprovalUI'
import ReplayFromStepOperation from './operations/ReplayFromStepOperation'

const TITLE = '操作'

/** 流程是否正在等待上传确认 */
function isWaitingForUpload(context) {
  const w = context?.waitingFor
  return Boolean(context?.running && w && (w.tool_ui === 'upload_confirm' || w.tool_ui === 'file_upload'))
}

/** 流程是否正在等待审核 */
function isWaitingForApproval(context) {
  const w = context?.waitingFor
  return Boolean(context?.running && w && w.tool_ui === 'approval')
}

/**
 * 判断是否为「上传文件」步骤（仅此步骤显示上传操作）
 */
function isUploadStep(step) {
  if (!step) return false
  const id = step.step_id ?? step.activity_id ?? ''
  const name = step.name ?? ''
  return id === 'upload' || name === '上传文件'
}

/**
 * 判断是否为「打包 ZIP」步骤
 */
function isZipFolderStep(step) {
  if (!step) return false
  const id = step.step_id ?? step.activity_id ?? ''
  const name = step.name ?? ''
  return id === 'zip_folder' || name === '打包 ZIP'
}

/**
 * 判断是否为审核步骤
 */
function isApprovalStep(step, context) {
  return Boolean(context?.isApprovalStep)
}

/**
 * 当前流程是否正在等待本步骤的 zip_password 输入（step_id 匹配或当前即为 zip_folder 步骤）
 */
function isWaitingZipPasswordForStep(step, context) {
  const w = context?.waitingFor
  if (!w || w.tool_ui !== 'zip_password') return false
  const stepId = step?.step_id ?? step?.activity_id ?? step?.name
  return String(w.step_id) === String(stepId) || isZipFolderStep(step)
}

/**
 * 是否显示「从此步骤重新执行」
 */
function canReplayFromStep(step, context) {
  if (!step || step.status !== 'COMPLETED') return false
  if (isApprovalStep(step, context) || isUploadStep(step)) return false
  return typeof context?.onReplayFromStep === 'function'
}

/** 注册表：按优先级匹配，返回 { title, Component, props, actionable }。actionable 由平台用于收起/遮罩，不交给 tool。 */
const REGISTRY = [
  {
    match: (step, ctx) => isZipFolderStep(step),
    getUI: (step, ctx) => ({
      title: TITLE,
      Component: ZipPasswordForm,
      actionable: isWaitingZipPasswordForStep(step, ctx),
      props: {
        workflowId: ctx.workflowId,
        runId: ctx.runId,
        stepId: step?.step_id ?? step?.activity_id ?? step?.name,
        workflowData: ctx.workflowData,
        onError: ctx.onError,
        onSignalSent: ctx.onSignalSent,
      },
    }),
  },
  {
    match: (step, ctx) => isApprovalStep(step, ctx),
    getUI: (step, ctx) => ({
      title: TITLE,
      Component: ApprovalUI,
      actionable: isWaitingForApproval(ctx),
      props: {
        workflowId: ctx.workflowId,
        runId: ctx.runId,
        stepId: step?.step_id ?? step?.activity_id ?? step?.name,
        workflowData: ctx.workflowData,
        onError: ctx.onError,
        onSignalSent: ctx.onSignalSent,
      },
    }),
  },
  {
    match: (step) => isUploadStep(step),
    getUI: (step, ctx) => ({
      title: TITLE,
      Component: UploadConfirm,
      actionable: isWaitingForUpload(ctx),
      props: {
        workflowId: ctx.workflowId,
        runId: ctx.runId,
        stepId: step?.step_id ?? step?.activity_id ?? step?.name ?? 'upload',
        workflowData: ctx.workflowData,
        onError: ctx.onError,
        onSignalSent: ctx.onSignalSent,
      },
    }),
  },
  {
    match: (step, ctx) => canReplayFromStep(step, ctx),
    getUI: (step, ctx) => ({
      title: TITLE,
      Component: ReplayFromStepOperation,
      actionable: true,
      props: {
        onReplay: ctx.onReplayFromStep,
        signalling: ctx.signalling,
      },
    }),
  },
]

/**
 * 根据步骤与流程上下文解析应展示的步骤操作 UI。
 * @param {object} step - 当前步骤
 * @param {object} context - { workflowId, runId, workflowData, waitingFor, isApprovalStep, running, onReplayFromStep, signalling, onError, onSignalSent }
 * @returns {{ title: string, Component: React.ComponentType, props: object } | null}
 */
export function getStepOperationUI(step, context) {
  if (!step) return null
  for (const { match, getUI } of REGISTRY) {
    if (match(step, context)) return getUI(step, context)
  }
  return null
}

/**
 * Hook：返回当前步骤在详情面板中应渲染的操作 UI。
 * 框架只需渲染「操作」标题 + Component，无需为不同 tool 写分支。
 * @param {object} step - 当前步骤
 * @param {object} context - 同上
 */
export function useStepOperationUI(step, context) {
  return getStepOperationUI(step, context)
}
