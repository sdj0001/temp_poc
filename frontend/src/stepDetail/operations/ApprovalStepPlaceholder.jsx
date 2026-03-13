/** 审核步骤在流程未运行时的占位说明；由 stepOperationUIRegistry 唤起。 */
export default function ApprovalStepPlaceholder() {
  return (
    <p className="step-operation-placeholder">
      本步骤为审核。流程运行中并等待审核时，可在此进行通过/拒绝操作。
    </p>
  )
}
