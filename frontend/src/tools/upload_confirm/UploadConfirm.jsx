import { useState, useRef, useEffect } from 'react'
import { getStepDirFiles, uploadStepFile, signalUploadComplete } from '../../api'

/** 步骤「上传文件」的 UI：拖拽/选择文件、列表、开始执行。disabled 时仅展示、不可操作。 */
export default function UploadConfirm({ workflowId, runId, stepId = 'upload', workflowData, onError, onSignalSent, disabled }) {
  const [fileList, setFileList] = useState({ input: [], output: [] })
  const [uploading, setUploading] = useState(false)
  const [signalling, setSignalling] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef(null)
  const isDisabled = Boolean(disabled) || uploading || signalling

  useEffect(() => {
    if (!workflowId || !runId || !stepId) {
      setFileList({ input: [], output: [] })
      return
    }
    getStepDirFiles(workflowId, runId, stepId)
      .then((res) => setFileList({ input: res.input || [], output: res.output || [] }))
      .catch(() => setFileList({ input: [], output: [] }))
  }, [workflowId, runId, stepId])

  const refreshFiles = () => {
    if (!workflowId || !runId || !stepId) return
    getStepDirFiles(workflowId, runId, stepId)
      .then((res) => setFileList({ input: res.input || [], output: res.output || [] }))
      .catch(() => {})
  }

  const onFileSelect = async (fileListFromInput) => {
    const list = fileListFromInput ? Array.from(fileListFromInput) : []
    if (!list.length || !workflowId || !runId) return
    setUploading(true)
    if (onError) onError(null)
    try {
      for (const file of list) {
        await uploadStepFile(workflowId, runId, stepId, file, 'input')
      }
      refreshFiles()
    } catch (err) {
      if (onError) onError(err.message || String(err))
    } finally {
      setUploading(false)
    }
  }

  const onDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    const list = e.dataTransfer.files ? Array.from(e.dataTransfer.files) : []
    onFileSelect(list)
  }

  const onDragOver = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setDragOver(true)
  }

  const onDragLeave = (e) => {
    e.preventDefault()
    e.stopPropagation()
    if (!e.currentTarget.contains(e.relatedTarget)) setDragOver(false)
  }

  const onUploadComplete = async () => {
    if (!workflowId || !runId) return
    setSignalling(true)
    if (onError) onError(null)
    try {
      await signalUploadComplete(workflowId, runId)
      if (onSignalSent) onSignalSent()
    } catch (e) {
      if (onError) onError(e.message || String(e))
    } finally {
      setSignalling(false)
    }
  }

  const stepFileUrl = (subdir, name) => {
    const base = import.meta.env.VITE_API_BASE || '/api'
    return `${base}/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepId)}/file?subdir=${encodeURIComponent(subdir)}&name=${encodeURIComponent(name)}`
  }

  return (
    <div className="upload-complete-actions review-actions card">
      <h3>上传文件</h3>
      {disabled && (
        <p className="step-operation-disabled-hint">流程未在等待上传确认，操作暂不可用。</p>
      )}
      {!runId ? (
        <p className="error">run_id 未就绪，请稍候或刷新页面后再上传。</p>
      ) : (
        <>
          <p>将 Excel 等输入文件拖入下方区域或点击选择（可多选）。上传后请核对下方文件列表，确认无误后点击「开始执行」。</p>
          <div
            className={`upload-zone upload-drop-zone ${dragOver && !isDisabled ? 'upload-drop-zone-active' : ''} ${uploading ? 'upload-zone-busy' : ''} ${isDisabled ? 'upload-zone-disabled' : ''}`}
            onDragEnter={isDisabled ? undefined : onDragOver}
            onDragOver={isDisabled ? undefined : onDragOver}
            onDragLeave={isDisabled ? undefined : onDragLeave}
            onDrop={isDisabled ? (e) => e.preventDefault() : onDrop}
            onClick={isDisabled ? undefined : () => fileInputRef.current?.click()}
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
              disabled={isDisabled}
              onChange={(e) => {
                const list = e.target.files ? Array.from(e.target.files) : []
                e.target.value = ''
                onFileSelect(list)
              }}
              className="upload-zone-input-hidden"
              aria-hidden="true"
              tabIndex={-1}
            />
            <span className="upload-zone-text">
              {uploading ? '上传中…' : dragOver && !isDisabled ? '松开以添加文件' : '将文件拖入此处或点击选择（可多选）'}
            </span>
          </div>
          {fileList.input?.length > 0 && (
            <div className="uploaded-files">
              <strong>已上传（{fileList.input.length} 个），请核对后点击「开始执行」：</strong>
              <ul>
                {fileList.input.map((f, i) => (
                  <li key={i}>
                    <a href={stepFileUrl('input', f.name)} target="_blank" rel="noopener noreferrer">📄 {f.name}</a>
                    {' '}
                    <a href={stepFileUrl('input', f.name)} download={f.name}>下载</a>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="upload-complete-submit">
            <button type="button" className="primary" onClick={onUploadComplete} disabled={isDisabled}>
              {signalling ? '提交中...' : '开始执行'}
            </button>
            <p className="upload-complete-hint">确认文件无误后点击，将从「列出 Excel 文件」起执行后续步骤。</p>
          </div>
        </>
      )}
    </div>
  )
}
