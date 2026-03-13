import { useState } from 'react'
import { signalZipPassword } from '../../api'

/** 步骤「打包 ZIP」需密码时的 UI：输入密码、提交。disabled 时仅展示、不可操作。 */
export default function ZipPasswordForm({ workflowId, runId, stepId, workflowData, onError, onSignalSent, disabled }) {
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const isDisabled = disabled || submitting

  const handleSubmit = async (e) => {
    e?.preventDefault()
    if (!password.trim()) return
    setSubmitting(true)
    if (onError) onError(null)
    try {
      await signalZipPassword(workflowId, runId, password.trim())
      setPassword('')
      if (onSignalSent) onSignalSent()
    } catch (e) {
      if (onError) onError(e.message || String(e))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="upload-complete-actions review-actions card zip-password-card">
      <h3>ZIP 密码</h3>
      {disabled && (
        <p className="step-operation-disabled-hint">流程尚未执行到本步骤或未在等待 ZIP 密码，操作暂不可用。</p>
      )}
      <p>本流程已配置为加密 ZIP，请输入密码后点击「确认」继续打包。</p>
      <form onSubmit={handleSubmit} className="zip-password-form">
        <label>
          <span>密码：</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="请输入 ZIP 密码"
            autoComplete="off"
            disabled={isDisabled}
          />
        </label>
        <button type="submit" className="primary" disabled={isDisabled || !password.trim()}>
          {submitting ? '提交中...' : '确认'}
        </button>
      </form>
    </div>
  )
}
