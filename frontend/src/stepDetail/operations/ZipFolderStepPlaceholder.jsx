/** 打包 ZIP 步骤在未等待密码时的占位说明；由 stepOperationUIRegistry 唤起。 */
export default function ZipFolderStepPlaceholder() {
  return (
    <p className="step-operation-placeholder">
      本步骤为打包 ZIP。若流程配置了加密 ZIP，执行到此处时将在此显示密码输入框。
    </p>
  )
}
