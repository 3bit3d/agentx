// Model field: a dropdown of the provider's models (with the ▼ arrow) that also takes a typed name.
// The whole list shows when it opens; typing narrows it.
import { Autocomplete, TextField, createFilterOptions } from '@mui/material'
import { t } from '../i18n'

const filter = createFilterOptions<string>()

export default function ModelInput({ options, value, onChange, size }: {
  options: string[]; value: string; onChange: (v: string) => void; size?: 'small' | 'medium'
}) {
  return (
    <Autocomplete freeSolo forcePopupIcon openOnFocus fullWidth disableClearable size={size} options={options} value={value}
      onChange={(_, m) => onChange(m ?? '')} onInputChange={(_, m, reason) => { if (reason === 'input') onChange(m) }}
      // the text already in the box is the current choice, not a search: show every model then
      filterOptions={(opts, state) => (state.inputValue === value ? opts : filter(opts, state))}
      slotProps={{ listbox: { style: { maxHeight: 320 } } }}
      renderInput={(params) => <TextField {...params} label="Model"
        helperText={options.length > 12 ? t('{n} model, gõ để tìm', { n: options.length }) : undefined} />} />
  )
}
