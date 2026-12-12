import test from 'node:test'
import assert from 'node:assert/strict'
import { readThemePreference, saveThemePreference, themes, themeVariables, THEME_STORAGE_KEY } from '../src/utils/theme.ts'

test('theme preference survives a new page load without changing unrelated local data', () => {
  const data = new Map([['meeting-draft', 'keep this draft']])
  const storage = { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => { data.set(key, value) } }
  for (const theme of themes) {
    assert.equal(saveThemePreference(theme.id, storage), true)
    assert.equal(readThemePreference(storage), theme.id)
    assert.equal(data.get('meeting-draft'), 'keep this draft')
  }
  data.set(THEME_STORAGE_KEY, 'invalid-or-retired-theme')
  assert.equal(readThemePreference(storage), 'forest')
})

test('disabled browser storage does not prevent theme selection or application startup', () => {
  const blocked = { getItem: () => { throw new Error('SecurityError') }, setItem: () => { throw new Error('QuotaExceededError') } }
  assert.equal(readThemePreference(blocked), 'forest')
  assert.equal(saveThemePreference('ocean', blocked), false)
  assert.equal(themeVariables('ocean')['--app-accent'], '#245b93')
})

function contrast(first: string, second: string): number {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map(index => {
      const channel = parseInt(hex.slice(index, index + 2), 16) / 255
      return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4
    })
    return .2126 * r! + .7152 * g! + .0722 * b!
  }
  const a = luminance(first), b = luminance(second)
  return (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
}

test('all palettes keep readable content and primary buttons, with consistent status meanings', () => {
  const reference = themeVariables('forest')
  for (const theme of themes) {
    const vars = themeVariables(theme.id)
    for (const background of ['--app-page', '--app-surface', '--app-sidebar', '--app-surface-soft', '--app-accent-soft']) {
      for (const foreground of ['--app-text', '--app-text-strong', '--app-muted', '--app-accent']) {
        assert.ok(contrast(vars[foreground]!, vars[background]!) >= 4.5, `${theme.id}: ${foreground} on ${background}`)
      }
    }
    for (const background of ['--app-accent', '--app-accent-hover', '--app-accent-active']) {
      assert.ok(contrast(vars['--app-on-accent']!, vars[background]!) >= 4.5, `${theme.id}: primary button ${background}`)
    }
    for (const role of ['success', 'warning', 'danger', 'info']) assert.equal(vars[`--el-color-${role}`], reference[`--el-color-${role}`])
  }
})
