import { useState } from 'react'
import { signalReview } from '../../api'

function RejectModal({ open, onClose, onSubmit, signalling }) {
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

/** 审核步骤的 UI：通过/拒绝、备注、拒绝弹框。状态内聚在本组件。disabled 时仅展示、不可操作。 */
export default function ApprovalUI({ workflowId, runId, stepId, workflowData, onError, onSignalSent, disabled }) {
  const [reviewComments, setReviewComments] = useState('')
  const [rejectModalOpen, setRejectModalOpen] = useState(false)
  const [signalling, setSignalling] = useState(false)
  const isDisabled = disabled || signalling

  const handleReview = async (approved, resumeFromStep, comments) => {
    setSignalling(true)
    if (onError) onError(null)
    try {
      await signalReview(workflowId, approved, runId, resumeFromStep, comments || reviewComments)
      if (onSignalSent) onSignalSent()
    } catch (e) {
      if (onError) onError(e.message || String(e))
    } finally {
      setSignalling(false)
    }
  }

  return (
    <>
      <div className="review-actions">
        {disabled && (
          <p className="step-operation-disabled-hint">流程尚未到达审核步骤或未在等待审核，操作暂不可用。</p>
        )}
        <p>请审核压缩包内容后选择：</p>
        <div className="review-comments-field">
          <label>备注（可选）</label>
          <textarea
            value={reviewComments}
            onChange={(e) => setReviewComments(e.target.value)}
            placeholder="通过/拒绝时可填写备注"
            rows={2}
            disabled={isDisabled}
          />
        </div>
        <button type="button" onClick={() => handleReview(true, null, reviewComments)} disabled={isDisabled}>
          {signalling ? '提交中...' : '通过'}
        </button>
        <button type="button" className="reject" onClick={() => setRejectModalOpen(true)} disabled={isDisabled}>
          {signalling ? '提交中...' : '拒绝'}
        </button>
      </div>
      <RejectModal
        open={rejectModalOpen}
        onClose={() => setRejectModalOpen(false)}
        onSubmit={(resumeFromStep, comments) => handleReview(false, resumeFromStep, comments)}
        signalling={signalling}
      />
    </>
  )
}
