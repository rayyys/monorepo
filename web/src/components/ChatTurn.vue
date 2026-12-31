<script setup lang="ts">
import { computed } from 'vue'
import type { AskMeta } from '../types'
import ResultPanel from './ResultPanel.vue'

export interface ChatTurnData {
  id: number
  question: string
  phase: 'loading' | 'result' | 'error'
  meta: AskMeta | null
  summary: string
  streaming: boolean
  error: string
}

const props = defineProps<{
  turn: ChatTurnData
  /** 是否是最后一轮：只有最后一轮展示追问 chips */
  latest: boolean
}>()

const emit = defineEmits<{
  (e: 'ask', question: string): void
}>()

const panelPhase = computed(() => props.turn.phase)
</script>

<template>
  <article class="turn">
    <!-- 用户消息：靠右 -->
    <div class="row row-user">
      <div class="bubble-user">
        <p class="user-text">{{ turn.question }}</p>
      </div>
      <span class="avatar avatar-user" aria-hidden="true">我</span>
    </div>

    <!-- 助手消息：靠左 -->
    <div class="row row-assistant">
      <span class="avatar avatar-ai" aria-hidden="true">
        <svg viewBox="0 0 28 28" width="26" height="26" focusable="false">
          <rect width="28" height="28" rx="8" fill="#0d9488" />
          <rect x="6.4" y="14.2" width="3.6" height="7.4" rx="1.4" fill="#ffffff" />
          <rect x="12.2" y="9.8" width="3.6" height="11.8" rx="1.4" fill="#ffffff" />
          <rect x="18" y="6.2" width="3.6" height="15.4" rx="1.4" fill="#ffffff" opacity="0.86" />
        </svg>
      </span>

      <div class="assistant-body">
        <ResultPanel
          :phase="panelPhase"
          :meta="turn.meta"
          :summary="turn.summary"
          :streaming="turn.streaming"
          :error="turn.error"
          :question="turn.question"
          :latest="latest"
          @ask="(q: string) => emit('ask', q)"
        />
      </div>
    </div>
  </article>
</template>

<style scoped>
.turn {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}

/* ---------- 用户气泡 ---------- */
.row-user {
  justify-content: flex-end;
}

.bubble-user {
  max-width: 76%;
  padding: 10px 16px;
  border-radius: 16px 16px 5px 16px;
  background: var(--teal);
  color: #ffffff;
  box-shadow: 0 6px 16px -10px rgba(13, 148, 136, 0.75);
}

.user-text {
  font-size: 15px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

/* ---------- 头像 ---------- */
.avatar {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  user-select: none;
}

.avatar-user {
  background: #e2e8f0;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}

.avatar-ai {
  margin-top: 1px;
  border-radius: 9px;
  box-shadow: 0 4px 10px -5px rgba(13, 148, 136, 0.55);
}

.avatar-ai svg {
  display: block;
}

/* ---------- 助手内容 ---------- */
.row-assistant {
  align-items: flex-start;
}

.assistant-body {
  flex: 1;
  min-width: 0;
}

@media (max-width: 720px) {
  .bubble-user {
    max-width: 86%;
  }
}
</style>
