import { useState, useEffect } from 'react'
import Typography from '@mui/material/Typography'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import { getComputeFactors } from '../api'

/** 使用示例：静态 YAML 片段，展示如何配置计算引擎 */
const USAGE_EXAMPLES = [
  {
    title: '示例 1：交易记录按年/季/月/日汇总',
    description: '用户上传 Excel 交易明细（含 date、amount 等列），先派生时间维度（年、季、月、日），再按不同粒度聚合，输出多张统计表。',
    yaml: `inputs:
  - id: raw
    source: excel
operations:
  - type: derive_columns
    inputs: [raw]
    outputs: [with_time]
    params:
      columns:
        year: "year:date"
        quarter: "quarter:date"
        month: "month:date"
        day: "day:date"
  - type: aggregate
    inputs: [with_time]
    outputs: [by_year]
    params:
      group_by: [year]
      measures: [{ column: amount, agg: sum, output: total }]
  - type: aggregate
    inputs: [with_time]
    outputs: [by_month]
    params:
      group_by: [year, month]
      measures: [{ column: amount, agg: sum, output: total }]
outputs:
  - dataset: by_year
    params: { path: by_year.xlsx }
  - dataset: by_month
    params: { path: by_month.xlsx }`,
  },
  {
    title: '示例 2：先过滤再聚合',
    description: '只统计状态为「已结算」的记录，再按类型汇总。',
    yaml: `inputs:
  - id: raw
    source: excel
operations:
  - type: filter
    inputs: [raw]
    outputs: [settled]
    params:
      condition: { column: status, op: "==", value: "已结算" }
  - type: aggregate
    inputs: [settled]
    outputs: [by_type]
    params:
      group_by: [type]
      measures:
        - { column: amount, agg: sum, output: total }
        - { column: id, agg: count, output: count }
outputs:
  - dataset: by_type
    params: { path: summary.xlsx }`,
  },
  {
    title: '示例 3：选择列与派生列组合',
    description: '从原始表选取部分列，再根据日期列派生季度，用于后续透视或报表。',
    yaml: `inputs:
  - id: raw
    source: excel
operations:
  - type: select_columns
    inputs: [raw]
    outputs: [cols]
    params:
      columns: [date, product_id, amount]
  - type: derive_columns
    inputs: [cols]
    outputs: [with_quarter]
    params:
      columns: { quarter: "quarter:date" }
outputs:
  - dataset: with_quarter
    params: { path: with_quarter.xlsx }`,
  },
]

function FactorCard({ factor, expanded, onToggle }) {
  const schema = factor.params_schema || {}
  const schemaKeys = typeof schema === 'object' && !Array.isArray(schema) ? Object.keys(schema) : []

  return (
    <div className="tool-card compute-factor-card">
      <div
        className="tool-card-header compute-factor-header"
        onClick={() => onToggle(factor.id)}
        role="button"
        aria-expanded={expanded}
      >
        <span className="tool-id">{factor.id}</span>
        <span className="tool-name">{factor.name}</span>
        <span className="tool-category">{factor.category || 'compute'}</span>
      </div>
      {expanded && (
        <div className="tool-card-body">
          <p className="tool-desc">{factor.description}</p>
          {schemaKeys.length > 0 && (
            <>
              <h4>参数说明</h4>
              <ul className="tool-params compute-params">
                {schemaKeys.map((key) => (
                  <li key={key}>
                    <code>{key}</code>
                    <span className="param-desc"> — {String(schema[key])}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  )
}

export default function ComputePage({ onBack }) {
  const [factors, setFactors] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [expandedId, setExpandedId] = useState(null)
  const [exampleTab, setExampleTab] = useState(0)

  useEffect(() => {
    getComputeFactors()
      .then((d) => {
        setFactors(Array.isArray(d.factors) ? d.factors : [])
        setError(null)
      })
      .catch((e) => {
        setError(e.message || '请求失败')
        setFactors([])
      })
      .finally(() => setLoading(false))
  }, [])

  const byCategory = factors.reduce((acc, f) => {
    const cat = f.category || 'compute'
    if (!acc[cat]) acc[cat] = []
    acc[cat].push(f)
    return acc
  }, {})
  const categoryOrder = ['aggregation', 'transform', 'compute']

  return (
    <div className="page compute-page">
      <button type="button" className="back" onClick={onBack}>
        ← 返回
      </button>
      <h1>计算引擎</h1>

      <section className="compute-intro card">
        <h2>简介</h2>
        <p>
          计算引擎根据<strong>配置</strong>对多张输入数据集执行一系列运算（由「计算因子」组成），得到多张目标数据集，并可导出为 Excel 等格式。
        </p>
        <ul>
          <li>
            <strong>配置驱动</strong>：通过 YAML/JSON 定义 inputs、operations、outputs，新增统计或报表时只需改配置，无需改代码。
          </li>
          <li>
            <strong>计算因子</strong>：每种运算（如聚合、派生列、过滤、选择列）对应一个可注册的因子，引擎按依赖顺序执行。
          </li>
          <li>
            <strong>与流程对接</strong>：可在 workflow 的某一步中调用引擎：读取该步输入目录的 Excel → 按定义执行计算 → 将结果写入输出目录。
          </li>
        </ul>
      </section>

      <section className="compute-factors">
        <h2>计算因子</h2>
        <p className="page-desc">当前已注册的因子类型。在配置的 operations 中通过 <code>type</code> 引用。</p>
        {loading && <p className="loading-hint">加载中…</p>}
        {error && (
          <div className="error-box">
            错误: {error}
            <p className="tool-error-hint">请确认后端已启动，且已安装 autofabric.compute 模块。</p>
          </div>
        )}
        {!loading && !error && factors.length === 0 && <p className="empty-hint">暂无计算因子</p>}
        {!loading && !error && factors.length > 0 && (
          <div className="tools-list compute-factors-list">
            {categoryOrder.concat(Object.keys(byCategory).filter((c) => !categoryOrder.includes(c))).map((cat) => {
              const list = byCategory[cat]
              if (!list || list.length === 0) return null
              return (
                <div key={cat} className="tool-category-group">
                  <h3 className="tool-category-title">{cat}</h3>
                  {list.map((f) => (
                    <FactorCard
                      key={f.id}
                      factor={f}
                      expanded={expandedId === f.id}
                      onToggle={(id) => setExpandedId(expandedId === id ? null : id)}
                    />
                  ))}
                </div>
              )
            })}
          </div>
        )}
      </section>

      <section className="compute-examples card">
        <h2>使用示例</h2>
        <p className="page-desc">以下为典型配置片段（YAML），可在流程定义或步骤配置中引用。</p>
        <Tabs value={exampleTab} onChange={(_, v) => setExampleTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }}>
          {USAGE_EXAMPLES.map((ex, i) => (
            <Tab key={i} label={ex.title} id={`compute-example-tab-${i}`} aria-controls={`compute-example-panel-${i}`} />
          ))}
        </Tabs>
        {USAGE_EXAMPLES.map((ex, i) => (
          <div
            key={i}
            id={`compute-example-panel-${i}`}
            role="tabpanel"
            hidden={exampleTab !== i}
            aria-labelledby={`compute-example-tab-${i}`}
          >
            <Typography variant="subtitle2" color="text.secondary" sx={{ mb: 1 }}>
              {ex.description}
            </Typography>
            <pre className="compute-example-yaml">{ex.yaml}</pre>
          </div>
        ))}
      </section>
    </div>
  )
}
