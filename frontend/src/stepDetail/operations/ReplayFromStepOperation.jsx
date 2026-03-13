/** 步骤操作：从此步骤重新执行。由 stepOperationUIRegistry 唤起，框架不感知具体 tool。 */
export default function ReplayFromStepOperation({ onReplay, signalling }) {
  return (
    <div className="step-replay-from-actions">
      <button type="button" className="step-replay-btn primary" onClick={() => onReplay()} disabled={signalling}>
        {signalling ? '提交中...' : '从此步骤重新执行'}
      </button>
      <p className="step-replay-hint">将从本步骤起重新执行后续步骤，本步骤及之后的步骤将变为待执行。</p>
    </div>
  )
}
