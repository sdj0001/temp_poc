/**
 * 步骤「输入/输出」展示组件：仅负责渲染 getStepInputOutputDisplay 返回的数据，不关心 step_id 或 API。
 */
import React from 'react'
import Typography from '@mui/material/Typography'
import Box from '@mui/material/Box'
import List from '@mui/material/List'
import ListItem from '@mui/material/ListItem'
import ListItemText from '@mui/material/ListItemText'

export function StepInputOutputView({ inputSummary, outputSummary }) {
  if (!inputSummary && !outputSummary) return null

  const renderItems = (items) => {
    const list = Array.isArray(items) ? items : []
    if (!list.length) return null
    return (
      <List dense disablePadding sx={{ listStyle: 'none', pl: 0 }}>
        {list.map((item, i) => {
          if (item.type === 'file' && item.href) {
            return (
              <ListItem key={i} disablePadding sx={{ py: 0.25 }}>
                <ListItemText
                  primary={
                    <span>
                      <a href={item.href} target="_blank" rel="noopener noreferrer" style={{ color: '#8ab4f8', marginRight: 8 }}>
                        📄 {item.label}
                      </a>
                      {item.download ? (
                        <a href={item.href} download={item.download} style={{ color: '#9aa0a6', fontSize: '0.85rem' }}>
                          下载
                        </a>
                      ) : null}
                    </span>
                  }
                />
              </ListItem>
            )
          }
          return (
            <ListItem key={i} disablePadding sx={{ py: 0.25 }}>
              <ListItemText primary={item.label} primaryTypographyProps={{ variant: 'body2', color: 'text.secondary' }} />
            </ListItem>
          )
        })}
      </List>
    )
  }

  return (
    <Box sx={{ mb: 2 }}>
      {inputSummary && (
        <Box sx={{ mb: 2 }}>
          <Typography variant="subtitle2" color="text.primary" sx={{ fontWeight: 600, mb: 0.5 }}>
            {inputSummary.title}
          </Typography>
          {renderItems(inputSummary.items)}
        </Box>
      )}
      {outputSummary && (
        <Box>
          <Typography variant="subtitle2" color="text.primary" sx={{ fontWeight: 600, mb: 0.5 }}>
            {outputSummary.title}
          </Typography>
          {renderItems(outputSummary.items)}
        </Box>
      )}
    </Box>
  )
}
