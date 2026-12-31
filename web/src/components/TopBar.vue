<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  /** /api/health 返回的 llm 字段；null 表示未拿到（未检查完或请求失败） */
  llm: string | null
  /** health 请求是否已有结果（成功或失败） */
  checked: boolean
}>()

type Tone = 'idle' | 'mock' | 'live'

const tone = computed<Tone>(() => {
  if (!props.checked || props.llm === null) return 'idle'
  return props.llm === 'mock' ? 'mock' : 'live'
})

const label = computed(() => {
  if (!props.checked) return '正在检查服务'
  if (props.llm === null) return '服务未连接'
  return props.llm === 'mock' ? '演示模式 · 本地引擎' : '模型已连接'
})
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <span class="logo" aria-hidden="true">
        <svg viewBox="0 0 28 28" width="28" height="28" focusable="false">
          <rect width="28" height="28" rx="8" fill="#0d9488" />
          <rect x="6.4" y="14.2" width="3.6" height="7.4" rx="1.4" fill="#ffffff" />
          <rect x="12.2" y="9.8" width="3.6" height="11.8" rx="1.4" fill="#ffffff" />
          <rect x="18" y="6.2" width="3.6" height="15.4" rx="1.4" fill="#ffffff" opacity="0.86" />
        </svg>
      </span>
      <span class="brand-name">AskData</span>
      <span class="brand-divider" aria-hidden="true"></span>
      <span class="brand-sub">自然语言数据分析台</span>
    </div>

    <div class="status" :class="`tone-${tone}`" role="status" aria-live="polite">
      <span class="status-dot" aria-hidden="true"></span>
      <span class="status-text">{{ label }}</span>
    </div>
  </header>
</template>

<style scoped>
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  height: 60px;
  padding: 0 24px 0 20px;
  background: #ffffff;
  border-bottom: 1px solid var(--border);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.logo {
  display: inline-flex;
  flex: none;
  border-radius: 8px;
  box-shadow: 0 4px 10px -4px rgba(13, 148, 136, 0.5);
}

.brand-name {
  font-size: 17px;
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--text);
  line-height: 1;
}

.brand-divider {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--border-strong);
}

.brand-sub {
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex: none;
  height: 32px;
  padding: 0 13px 0 11px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: #ffffff;
  font-size: 12.5px;
  font-weight: 500;
  color: #475569;
  white-space: nowrap;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #94a3b8;
  flex: none;
}

.tone-live .status-dot {
  background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.16);
}

.tone-live {
  border-color: #d3efdc;
  background: #f7fdf9;
  color: #166534;
}

.tone-mock .status-dot {
  background: #94a3b8;
  box-shadow: 0 0 0 3px rgba(148, 163, 184, 0.18);
}

@media (max-width: 720px) {
  .brand-divider,
  .brand-sub {
    display: none;
  }
}
</style>
