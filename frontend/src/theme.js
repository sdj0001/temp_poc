import { createTheme } from '@mui/material/styles'

/** Material Design 风格主题（深色，Google 蓝主色） */
export const appTheme = createTheme({
  palette: {
    mode: 'dark',
    primary: {
      main: '#1a73e8',
      light: '#4285f4',
      dark: '#1557b0',
    },
    secondary: {
      main: '#34a853',
    },
    background: {
      default: '#202124',
      paper: '#292a2d',
    },
    text: {
      primary: '#e8eaed',
      secondary: '#9aa0a6',
    },
    success: { main: '#34a853' },
    error: { main: '#ea4335' },
    warning: { main: '#f9ab00' },
  },
  typography: {
    fontFamily: '"Roboto", "Inter", "Helvetica", "Arial", sans-serif',
    h1: { fontWeight: 600 },
    h2: { fontWeight: 600 },
    h3: { fontWeight: 600 },
  },
  shape: {
    borderRadius: 8,
  },
  components: {
    MuiButton: {
      styleOverrides: {
        root: { textTransform: 'none' },
      },
    },
    MuiTab: {
      styleOverrides: {
        root: { textTransform: 'none' },
      },
    },
  },
})
