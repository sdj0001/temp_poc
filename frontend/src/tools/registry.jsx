/**
 * Tool UI 注册表：tool_ui id -> 组件。
 * 框架通过 useToolUI(data) 得到 data.waiting_for.tool_ui，再从这里取组件渲染，无需为每个 tool 写定制逻辑。
 */
import UploadConfirm from './upload_confirm/UploadConfirm'
import ZipPasswordForm from './zip_password/ZipPasswordForm'
import ApprovalUI from './approval/ApprovalUI'

export const TOOL_UI = {
  upload_confirm: UploadConfirm,
  file_upload: UploadConfirm, // same UI for new tools module file_upload
  zip_password: ZipPasswordForm,
  approval: ApprovalUI,
}

/**
 * 根据 getWorkflow 返回的 data 决定当前需要渲染的 Tool UI。
 * @param {{ waiting_for?: { tool_ui: string, step_id: string } | null, workflow_id?: string, run_id?: string, steps?: any[], review_history?: any[], workflow_state?: any }} data - 流程详情
 * @returns {{ component: React.ComponentType | null, props: object }} 若需要展示某 tool 的界面则返回 { component, props }，否则 { component: null, props: {} }
 */
export function getToolUIFromData(data) {
  const w = data?.waiting_for
  if (!w || !w.tool_ui) return { component: null, props: {} }
  const Component = TOOL_UI[w.tool_ui]
  if (!Component) return { component: null, props: {} }
  return {
    component: Component,
    props: {
      workflowId: data.workflow_id,
      runId: data.run_id,
      stepId: w.step_id,
      workflowData: data,
    },
  }
}

/**
 * Hook：返回当前应渲染的 Tool UI（由 data.waiting_for 驱动）。
 * 框架只需在详情页渲染 toolUI.component && <toolUI.component {...toolUI.props} />，无需 isFundPkg / step_id 等分支。
 */
export function useToolUI(data) {
  return getToolUIFromData(data)
}
