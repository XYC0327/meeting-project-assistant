<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Brush, Check } from '@element-plus/icons-vue'
import { applyTheme, readThemePreference, resolveThemeId, saveThemePreference, themes, THEME_STORAGE_KEY } from '../utils/theme'
import type { ThemeId } from '../utils/theme'

const selected = ref<ThemeId>(readThemePreference())
const canSave = ref(true)
const pickerOpen = ref(false)
const current = computed(() => themes.find(theme => theme.id === selected.value)!)
function chooseTheme(id: ThemeId) {
  selected.value = id
  applyTheme(id)
  canSave.value = saveThemePreference(id)
}
function syncTheme(event: StorageEvent) {
  if (event.key !== THEME_STORAGE_KEY && event.key !== null) return
  selected.value = resolveThemeId(event.newValue)
  applyTheme(selected.value)
}
onMounted(() => window.addEventListener('storage', syncTheme))
onUnmounted(() => window.removeEventListener('storage', syncTheme))
</script>

<template>
  <el-popover v-model:visible="pickerOpen" role="dialog" placement="bottom-end" trigger="click" :width="320" popper-class="theme-picker-popover" :show-arrow="false">
    <template #reference>
      <el-button class="theme-trigger" aria-label="选择页面配色" :aria-expanded="pickerOpen" @keydown.esc.stop.prevent="pickerOpen = false">
        <el-icon><Brush /></el-icon><span>外观</span><span class="theme-trigger-dot" :style="{ background: current.accent }" aria-hidden="true" />
      </el-button>
    </template>
    <div class="theme-picker-heading"><strong>页面配色</strong><span>选择你喜欢的工作空间</span></div>
    <div class="theme-options" role="group" aria-label="页面配色方案" @keydown.esc.stop.prevent="pickerOpen = false">
      <button v-for="theme in themes" :key="theme.id" type="button" class="theme-option" :class="{ selected: selected === theme.id }" :aria-pressed="selected === theme.id" @click="chooseTheme(theme.id)">
        <span class="theme-preview" :style="{ background: theme.page, '--preview-accent': theme.accent, '--preview-surface': theme.surface, '--preview-sidebar': theme.sidebar }" aria-hidden="true">
          <span class="theme-preview-sidebar" /><span class="theme-preview-content"><i /><b /><b /></span>
        </span>
        <span class="theme-option-name">{{ theme.name }}<el-icon v-if="selected === theme.id" aria-hidden="true"><Check /></el-icon></span>
        <span class="theme-option-description">{{ theme.description }}</span>
      </button>
    </div>
    <p class="theme-preference-note" role="status">{{ canSave ? '自动记住此浏览器的选择' : '浏览器未能保存偏好，本次选择仍可使用' }}</p>
  </el-popover>
</template>

<style>
.theme-trigger{gap:6px;flex-shrink:0}.theme-trigger .el-icon{font-size:15px}.theme-trigger-dot{width:10px;height:10px;border-radius:50%;margin-left:3px;box-shadow:0 0 0 2px var(--app-accent-soft)}
.theme-picker-popover.el-popover{max-width:calc(100vw - 24px);padding:18px;border-radius:14px;box-shadow:0 12px 36px color-mix(in srgb,var(--app-accent) 16%,transparent)}
.theme-picker-heading{display:grid;gap:6px;margin-bottom:16px}.theme-picker-heading strong{font-size:15px;color:var(--app-text-strong)}.theme-picker-heading>span{font-size:12px;color:var(--app-muted)}
.theme-options{display:grid;grid-template-columns:1fr 1fr;gap:12px}.theme-option{display:grid;gap:7px;min-width:0;border:1px solid var(--app-border);border-radius:10px;background:var(--app-surface);padding:9px;text-align:left;cursor:pointer;color:var(--app-text);transition:border-color .15s,box-shadow .15s}.theme-option:hover{border-color:var(--app-accent-border)}.theme-option.selected{border-color:var(--app-accent);box-shadow:0 0 0 1px var(--app-accent)}.theme-option:focus-visible{outline:3px solid var(--app-accent-border);outline-offset:3px}
.theme-preview{height:66px;border-radius:6px;overflow:hidden;display:flex;gap:7px;padding:7px;pointer-events:none}.theme-preview-sidebar{width:22%;border-radius:3px;background:var(--preview-sidebar)}.theme-preview-content{display:flex;flex:1;flex-direction:column;gap:5px}.theme-preview-content i{width:44%;height:7px;border-radius:2px;background:var(--preview-accent)}.theme-preview-content b{flex:1;background:var(--preview-surface);border-radius:3px;border-left:2px solid var(--preview-accent)}
.theme-option-name{display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:600}.theme-option-name .el-icon{color:var(--app-accent)}.theme-option-description{font-size:11px;color:var(--app-muted)}.theme-preference-note{margin:15px 0 0;font-size:11px;color:var(--app-muted);line-height:1.6}
@media(max-width:650px){.theme-trigger{margin-left:auto!important}}
</style>
