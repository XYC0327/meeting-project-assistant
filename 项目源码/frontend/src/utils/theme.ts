export const THEME_STORAGE_KEY = 'meeting-project-assistant:theme'

export const themes = [
  { id: 'forest', name: '松林绿', description: '温润自然', accent: '#285640', page: '#f4f3eb', surface: '#fffef9', sidebar: '#eeeee3', text: '#233d31', muted: '#596653', border: '#d9dfd2' },
  { id: 'ocean', name: '晴空蓝', description: '清爽专注', accent: '#245b93', page: '#f3f6fa', surface: '#ffffff', sidebar: '#eaf0f7', text: '#23374a', muted: '#58697b', border: '#d7e1ed' },
  { id: 'iris', name: '鸢尾紫', description: '柔和雅致', accent: '#685091', page: '#f7f4fa', surface: '#fffefe', sidebar: '#eeebf4', text: '#392f47', muted: '#695b77', border: '#e0d8e9' },
  { id: 'sand', name: '暖砂棕', description: '沉静舒适', accent: '#865635', page: '#f8f4ee', surface: '#fffdf9', sidebar: '#f1e9de', text: '#47392e', muted: '#6c5c4e', border: '#e3d7c8' },
] as const

export type ThemeId = typeof themes[number]['id']
type PreferenceStorage = Pick<Storage, 'getItem' | 'setItem'>

export function resolveThemeId(value: unknown): ThemeId {
  return themes.find(theme => theme.id === value)?.id ?? 'forest'
}

export function readThemePreference(storage?: PreferenceStorage): ThemeId {
  try { return resolveThemeId((storage ?? window.localStorage).getItem(THEME_STORAGE_KEY)) }
  catch { return 'forest' }
}

export function saveThemePreference(id: ThemeId, storage?: PreferenceStorage): boolean {
  try { (storage ?? window.localStorage).setItem(THEME_STORAGE_KEY, resolveThemeId(id)); return true }
  catch { return false }
}

function mix(color: string, background: string, amount: number): string {
  const rgb = (hex: string) => [1, 3, 5].map(index => parseInt(hex.slice(index, index + 2), 16))
  return '#' + rgb(color).map((channel, index) => Math.round(channel * amount + rgb(background)[index]! * (1 - amount)).toString(16).padStart(2, '0')).join('')
}

export function themeVariables(id: ThemeId): Record<string, string> {
  const theme = themes.find(item => item.id === resolveThemeId(id))!
  const vars: Record<string, string> = {
    '--app-page': theme.page,
    '--app-surface': theme.surface,
    '--app-sidebar': theme.sidebar,
    '--app-text': theme.text,
    '--app-text-strong': mix(theme.text, '#000000', .88),
    '--app-muted': theme.muted,
    '--app-border': theme.border,
    '--app-accent': theme.accent,
    '--app-accent-hover': mix(theme.accent, '#ffffff', .88),
    '--app-accent-active': mix(theme.accent, '#000000', .84),
    '--app-surface-soft': mix(theme.accent, theme.surface, .035),
    '--app-accent-soft': mix(theme.accent, theme.surface, .075),
    '--app-accent-border': mix(theme.accent, theme.surface, .36),
    '--app-hover': mix(theme.accent, theme.surface, .1),
    '--app-highlight': mix(theme.accent, theme.surface, .18),
    '--app-on-accent': '#ffffff',
  }
  // All themes share the same status meanings; only the brand palette changes.
  const semantic = { primary: theme.accent, success: '#2d764e', warning: '#946018', danger: '#b2433d', info: '#566779' }
  for (const [role, color] of Object.entries(semantic)) {
    vars[`--el-color-${role}`] = color
    for (const light of [3, 5, 7, 8, 9]) vars[`--el-color-${role}-light-${light}`] = mix(color, theme.surface, 1 - light / 10)
    vars[`--el-color-${role}-dark-2`] = mix(color, '#000000', .8)
  }
  Object.assign(vars, {
    '--el-bg-color': theme.surface,
    '--el-bg-color-page': theme.page,
    '--el-bg-color-overlay': theme.surface,
    '--el-fill-color-blank': theme.surface,
    '--el-fill-color': vars['--app-accent-soft'],
    '--el-fill-color-light': vars['--app-surface-soft'],
    '--el-fill-color-lighter': vars['--app-surface-soft'],
    '--el-fill-color-extra-light': vars['--app-surface-soft'],
    '--el-text-color-primary': theme.text,
    '--el-text-color-regular': theme.text,
    '--el-text-color-secondary': theme.muted,
    '--el-text-color-placeholder': theme.muted,
    '--el-border-color': theme.border,
    '--el-border-color-light': theme.border,
    '--el-border-color-lighter': theme.border,
    '--el-border-color-extra-light': theme.border,
    '--el-color-white': theme.surface,
  })
  return vars
}

export function applyTheme(id: ThemeId, root: HTMLElement = document.documentElement): void {
  root.dataset.theme = resolveThemeId(id)
  for (const [name, value] of Object.entries(themeVariables(id))) root.style.setProperty(name, value)
}

export function initializeTheme(): void { applyTheme(readThemePreference()) }
