/**
 * 步骤展示模型：根据 step 的 input/output、目录文件、产出文件，生成用户视角的「输入/输出」展示数据。
 * 纯数据层，不依赖 API 或 React，保持与 UI 和后端松耦合。
 *
 * 约定：
 * - step_id / activity_id 与后端活动名一致（upload, list_excel_files, read_excel_cell_b3, ...）。
 * - 返回结构：{ inputSummary: { title, items }, outputSummary: { title, items } }
 * - items 每项：{ type: 'file'|'text', label, href?, download?, name? }
 */

function basename(path) {
  if (path == null || typeof path !== 'string') return ''
  const s = path.replace(/\\/g, '/')
  const i = s.lastIndexOf('/')
  return i >= 0 ? s.slice(i + 1) : s
}

/**
 * @param {object} step - { step_id, activity_id, name, input, output }
 * @param {object} opts - { stepDirFiles: { input: [{name}], output: [{name}] }, artifactFiles: [{path,name,type,exists}], workflowId, runId, getStepFileUrl(workflowId, runId, stepId, subdir, name), getWorkflowFileUrl(workflowId, path), approvalResult?: { approved: boolean } }
 * @returns {{ inputSummary: { title: string, items: array }, outputSummary: { title: string, items: array } }}
 */
export function getStepInputOutputDisplay(step, opts) {
  if (!step || typeof step !== 'object') {
    return {
      inputSummary: { title: '输入', items: [{ type: 'text', label: '—' }] },
      outputSummary: { title: '输出', items: [{ type: 'text', label: '—' }] },
    }
  }
  const {
    stepDirFiles = { input: [], output: [] },
    artifactFiles = [],
    workflowId,
    runId,
    getStepFileUrl,
    getWorkflowFileUrl,
    approvalResult,
  } = opts || {}

  const stepId = step.step_id ?? step.activity_id ?? step.name ?? ''
  const id = String(stepId).toLowerCase()
  const inp = step.input && typeof step.input === 'object' ? step.input : {}
  const out = step.output && typeof step.output === 'object' ? step.output : {}

  const inputItems = []
  const outputItems = []

  // --- upload ---
  if (id === 'upload') {
    const list = stepDirFiles.input || []
    if (list.length > 0 && workflowId && runId && getStepFileUrl) {
      list.forEach((f) => {
        inputItems.push({
          type: 'file',
          label: f.name,
          href: getStepFileUrl(workflowId, runId, stepId, 'input', f.name),
          download: f.name,
          name: f.name,
        })
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '暂无上传文件' })
    return {
      inputSummary: { title: '上传的文件', items: inputItems },
      outputSummary: { title: '输出', items: [{ type: 'text', label: '无（本步骤仅接收上传）' }] },
    }
  }

  // --- approval（待用户批准）---
  if (id === 'approval' || step?.name === '待用户批准') {
    const zipArtifact = artifactFiles.find((a) => (a.type || '').toLowerCase() === 'zip' || (a.name || '').toLowerCase().endsWith('.zip'))
    if (zipArtifact?.path && workflowId && getWorkflowFileUrl) {
      inputItems.push({
        type: 'file',
        label: zipArtifact.name || basename(zipArtifact.path),
        href: getWorkflowFileUrl(workflowId, zipArtifact.path),
        download: zipArtifact.name || basename(zipArtifact.path),
        name: zipArtifact.name,
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '压缩包（来自上一步）' })

    if (approvalResult != null) {
      outputItems.push({
        type: 'text',
        label: approvalResult.approved ? '通过' : '拒绝',
      })
    } else {
      outputItems.push({ type: 'text', label: '待审核' })
    }
    return {
      inputSummary: { title: '输入（待审核的压缩包）', items: inputItems },
      outputSummary: { title: '审核结果', items: outputItems },
    }
  }

  // --- list_excel_files ---
  if (id === 'list_excel_files') {
    inputItems.push({ type: 'text', label: inp.directory || inp.input_dir || '输入目录' })
    const rows = out.rows || []
    if (rows.length > 0 && workflowId && getWorkflowFileUrl) {
      rows.forEach((row, i) => {
        const path = row.file || row.path
        if (path) {
          outputItems.push({
            type: 'file',
            label: basename(path) || `Excel ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    if (outputItems.length === 0) outputItems.push({ type: 'text', label: out.count === 0 ? '未找到 Excel 文件' : 'Excel 文件列表' })
    return {
      inputSummary: { title: '输入目录', items: inputItems },
      outputSummary: { title: '列出的 Excel 文件', items: outputItems },
    }
  }

  // --- read_excel_cell_b3 ---
  if (id === 'read_excel_cell_b3') {
    const fileRows = inp.file_rows || []
    if (fileRows.length > 0 && workflowId && getWorkflowFileUrl) {
      fileRows.forEach((row, i) => {
        const path = row.file || row.path
        if (path) {
          inputItems.push({
            type: 'file',
            label: basename(path) || `Excel ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '上一步的 Excel 文件' })

    const outRows = out.rows || []
    if (outRows.length > 0) {
      outRows.forEach((r) => {
        const name = r.fund_name ?? r.name ?? '—'
        outputItems.push({ type: 'text', label: `${basename(r.file || r.path || '')} → ${name}` })
      })
    }
    if (outputItems.length === 0) outputItems.push({ type: 'text', label: '已读取单元格（基金名）' })
    return {
      inputSummary: { title: '输入的 Excel 文件', items: inputItems },
      outputSummary: { title: '读取结果（基金名）', items: outputItems },
    }
  }

  // --- rename_files_by_fund_name ---
  if (id === 'rename_files_by_fund_name') {
    const fileRows = inp.file_rows || []
    if (fileRows.length > 0 && workflowId && getWorkflowFileUrl) {
      fileRows.forEach((row, i) => {
        const path = row.file || row.path
        if (path) {
          inputItems.push({
            type: 'file',
            label: basename(path) || `文件 ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    const outRows = out.rows || []
    if (outRows.length > 0 && workflowId && getWorkflowFileUrl) {
      outRows.forEach((row, i) => {
        const path = row.file || row.path
        if (path) {
          outputItems.push({
            type: 'file',
            label: basename(path) || `重命名后 ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '上一步的 Excel 文件' })
    if (outputItems.length === 0) outputItems.push({ type: 'text', label: '重命名后的文件' })
    return {
      inputSummary: { title: '输入文件（Excel）', items: inputItems },
      outputSummary: { title: '输出（重命名后）', items: outputItems },
    }
  }

  // --- excel_to_pdf ---
  if (id === 'excel_to_pdf') {
    const fileRows = inp.file_rows || []
    if (fileRows.length > 0 && workflowId && getWorkflowFileUrl) {
      fileRows.forEach((row, i) => {
        const path = row.file || row.path
        if (path) {
          inputItems.push({
            type: 'file',
            label: basename(path) || `Excel ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    const outRows = out.rows || []
    const pdfField = outRows[0] && ('pdf_file' in outRows[0]) ? 'pdf_file' : 'file'
    if (outRows.length > 0 && workflowId && getWorkflowFileUrl) {
      outRows.forEach((row, i) => {
        const path = row[pdfField] || row.file || row.path
        if (path) {
          outputItems.push({
            type: 'file',
            label: basename(path) || `PDF ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '上一步的 Excel 文件' })
    if (outputItems.length === 0) outputItems.push({ type: 'text', label: '转换后的 PDF' })
    return {
      inputSummary: { title: '输入的 Excel 文件', items: inputItems },
      outputSummary: { title: '输出的 PDF 文件', items: outputItems },
    }
  }

  // --- zip_folder ---
  if (id === 'zip_folder') {
    const fileRows = inp.file_rows || []
    const fileField = fileRows[0] && ('pdf_file' in fileRows[0]) ? 'pdf_file' : 'file'
    if (fileRows.length > 0 && workflowId && getWorkflowFileUrl) {
      fileRows.forEach((row, i) => {
        const path = row[fileField] || row.file || row.path
        if (path) {
          inputItems.push({
            type: 'file',
            label: basename(path) || `PDF ${i + 1}`,
            href: getWorkflowFileUrl(workflowId, path),
            download: basename(path),
            name: basename(path),
          })
        }
      })
    }
    const zipPath = out.zip_file || out.zip_path
    if (zipPath && workflowId && getWorkflowFileUrl) {
      outputItems.push({
        type: 'file',
        label: basename(zipPath) || '压缩包',
        href: getWorkflowFileUrl(workflowId, zipPath),
        download: basename(zipPath),
        name: basename(zipPath),
      })
    }
    if (inputItems.length === 0) inputItems.push({ type: 'text', label: '待打包的 PDF 文件' })
    if (outputItems.length === 0) outputItems.push({ type: 'text', label: '生成的 ZIP 文件' })
    return {
      inputSummary: { title: '输入的 PDF 文件', items: inputItems },
      outputSummary: { title: '输出的 ZIP 文件', items: outputItems },
    }
  }

  // --- send_approval_notification 等：仅展示原始结构 ---
  return {
    inputSummary: { title: '输入', items: [{ type: 'text', label: '见下方原始数据' }] },
    outputSummary: { title: '输出', items: [{ type: 'text', label: '见下方原始数据' }] },
  }
}
