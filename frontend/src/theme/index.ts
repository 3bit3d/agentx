// Able Pro look: Inter, primary #4680FF, page #F8F9FA, white cards with a 1px #E7EAEE border and 12px corners.
import { alpha, createTheme, type Theme } from '@mui/material/styles'

export const brand = {
  primary: '#4680FF',
  secondary: '#5B6B79',
  success: '#2CA87F',
  warning: '#E58A00',
  error: '#DC2626',
  info: '#3EC9D6',
  border: '#E7EAEE',
  borderStrong: '#BEC8D0',
  page: '#F8F9FA',
  soft: '#F3F5F7',
  text: '#131920',
  heading: '#1D2630',
  muted: '#5B6B79',
  logoFrom: '#B36AF7',
  logoTo: '#5B6CFF',
}

export function buildTheme(mode: 'light' | 'dark'): Theme {
  const dark = mode === 'dark'
  const paper = dark ? '#1E2128' : '#FFFFFF'
  const page = dark ? '#131920' : brand.page
  const border = dark ? '#2B3038' : brand.border
  const text = dark ? '#E7EAEE' : brand.text
  const muted = dark ? '#8996A4' : brand.muted

  return createTheme({
    palette: {
      mode,
      primary: { main: brand.primary, lighter: alpha(brand.primary, 0.1) } as never,
      secondary: { main: brand.secondary },
      success: { main: brand.success },
      warning: { main: brand.warning },
      error: { main: brand.error },
      info: { main: brand.info },
      background: { default: page, paper },
      text: { primary: text, secondary: muted },
      divider: border,
    },
    shape: { borderRadius: 8 },
    typography: {
      fontFamily: '"Inter", "Inter var", system-ui, sans-serif',
      fontSize: 14,
      h1: { fontSize: '2.125rem', fontWeight: 600 },
      h2: { fontSize: '1.875rem', fontWeight: 600 },
      h3: { fontSize: '1.5rem', fontWeight: 600 },
      h4: { fontSize: '1.25rem', fontWeight: 600 },
      h5: { fontSize: '1rem', fontWeight: 600 },
      h6: { fontSize: '0.875rem', fontWeight: 600 },
      subtitle1: { fontSize: '0.875rem', fontWeight: 600 },
      subtitle2: { fontSize: '0.75rem', fontWeight: 500, color: muted },
      body1: { fontSize: '0.875rem' },
      body2: { fontSize: '0.75rem' },
      caption: { fontSize: '0.75rem', color: muted },
      overline: { fontSize: '0.6875rem', fontWeight: 600, letterSpacing: 0, color: muted },
      button: { textTransform: 'none', fontWeight: 500 },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          body: { backgroundColor: page },
          '*::-webkit-scrollbar': { width: 8, height: 8 },
          '*::-webkit-scrollbar-thumb': { background: dark ? '#3A404A' : '#D5DBE1', borderRadius: 8 },
        },
      },
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiCard: {
        defaultProps: { elevation: 0 },
        styleOverrides: { root: { border: `1px solid ${border}`, borderRadius: 12 } },
      },
      MuiCardHeader: {
        styleOverrides: {
          root: { padding: '16px 20px', borderBottom: `1px solid ${border}` },
          title: { fontSize: '1rem', fontWeight: 600 },
        },
      },
      MuiCardContent: { styleOverrides: { root: { padding: 20, '&:last-child': { paddingBottom: 20 } } } },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: { root: { borderRadius: 8, padding: '7px 16px' }, sizeSmall: { padding: '4px 10px' } },
      },
      MuiIconButton: { styleOverrides: { root: { borderRadius: 8 } } },
      MuiChip: { styleOverrides: { root: { borderRadius: 6, fontWeight: 500 }, sizeSmall: { height: 22 } } },
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: 8,
            backgroundColor: paper,
            '& .MuiOutlinedInput-notchedOutline': { borderColor: dark ? '#3A404A' : brand.borderStrong },
            '&.MuiInputBase-sizeSmall .MuiOutlinedInput-input': { padding: '9.5px 12px' }, // 39px, same as a button
            // an icon in front/behind already gives the gap; keep MUI's zero padding on that side
            '&.MuiInputBase-adornedStart .MuiOutlinedInput-input': { paddingLeft: 0 },
            '&.MuiInputBase-adornedEnd .MuiOutlinedInput-input': { paddingRight: 0 },
          },
          input: { padding: '10.5px 14px' },

        },
      },
      MuiTab: { styleOverrides: { root: { minHeight: 46, textTransform: 'none', fontWeight: 500 } } },
      MuiTabs: { styleOverrides: { root: { minHeight: 46 } } },
      MuiTableCell: {
        styleOverrides: {
          root: { borderColor: border, padding: '12px 16px' },
          head: { fontWeight: 600, fontSize: '0.75rem', textTransform: 'uppercase', whiteSpace: 'nowrap', color: muted, background: dark ? '#22262E' : '#FAFAFB' },
        },
      },
      MuiTable: { styleOverrides: { root: { [`@media (max-width: 899px)`]: { minWidth: 640 } } } },
      MuiDialog: { styleOverrides: { paper: { borderRadius: 12 } } },
      MuiTooltip: { styleOverrides: { tooltip: { fontSize: '0.75rem', borderRadius: 6 } } },
      MuiLinearProgress: { styleOverrides: { root: { borderRadius: 6, height: 6 } } },
      MuiListItemButton: { styleOverrides: { root: { borderRadius: 8 } } },
    },
  })
}
