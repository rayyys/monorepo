<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'

const props = defineProps<{
  /** 正在加载 / 流式输出中：按钮禁用并显示 spinner */
  busy: boolean
}>()

const emit = defineEmits<{
  (e: 'submit', question: string): void
}>()

const MAX_HEIGHT = 160

const text = ref('')
const taRef = ref<HTMLTextAreaElement | null>(null)

const canSend = computed(() => text.value.trim().length > 0)

function autosize() {
  const el = taRef.value
  if (!el) return
  el.style.height = 'auto'
  const next = Math.min(el.scrollHeight, MAX_HEIGHT)
  el.style.height = `${next}px`
  el.style.overflowY = el.scrollHeight > MAX_HEIGHT ? 'auto' : 'hidden'
}

function submit() {
  const q = text.value.trim()
  if (!q || props.busy) return
  emit('submit', q)
  text.value = ''
  void nextTick(() => {
    autosize()
    taRef.value?.focus()
  })
}

function onKeydown(e: KeyboardEvent) {
  if (e.key !== 'Enter' || e.shiftKey) return
  // 中文输入法组词过程中按 Enter 是在确认候选词，不发送
  if (e.isComposing || e.keyCode === 229) return
  e.preventDefault()
  submit()
}

onMounted(() => {
  autosize()
  taRef.value?.focus()
})
</script>

<template>
  <form class="ask-box" :class="{ 'is-busy': busy }" @submit.prevent="submit">
    <textarea
      ref="taRef"
      v-model="text"
      class="ask-input thin-scroll"
      rows="1"
      placeholder="问点什么，例如：上个月哪个城市单量最高？"
      aria-label="输入你的问题"
      autocomplete="off"
      spellcheck="false"
      @keydown="onKeydown"
      @input="autosize"
    ></textarea>

    <div class="ask-foot">
      <span class="ask-hint">Enter 发送 · Shift + Enter 换行</span>
      <button
        type="submit"
        class="send-btn"
        :disabled="busy || !canSend"
        :aria-busy="busy"
        :title="busy ? '正在查询…' : '发送'"
        aria-label="发送"
      >
        <span v-if="busy" class="spinner" aria-hidden="true"></span>
        <svg
          v-else
          viewBox="0 0 16 16"
          width="16"
          height="16"
          fill="none"
          stroke="currentColor"
          stroke-width="2.1"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M8 12.8V3.4M3.6 7.8L8 3.4l4.4 4.4" />
        </svg>
      </button>
    </div>
  </form>
</template>

<style scoped>
.ask-box {
  background: #ffffff;
  border: 1px solid var(--border-strong);
  border-radius: 22px;
  box-shadow:
    0 1px 2px rgba(15, 23, 42, 0.04),
    0 12px 32px -18px rgba(15, 23, 42, 0.22);
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.ask-box:focus-within {
  border-color: var(--teal);
  box-shadow:
    0 0 0 3px var(--teal-ring),
    0 12px 32px -18px rgba(15, 23, 42, 0.22);
}

.ask-input {
  display: block;
  width: 100%;
  min-height: 26px;
  max-height: 160px;
  padding: 15px 20px 4px;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
  font-size: 15.5px;
  line-height: 1.6;
  color: var(--text);
  overflow-y: hidden;
}

.ask-input::placeholder {
  color: #9aa6b6;
}

.ask-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 12px 10px 20px;
}

.ask-hint {
  font-size: 12px;
  color: var(--faint);
  user-select: none;
}

.send-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--teal);
  color: #ffffff;
  box-shadow: 0 6px 14px -8px rgba(13, 148, 136, 0.8);
  transition:
    background-color 0.15s ease,
    opacity 0.15s ease,
    transform 0.1s ease;
}

.send-btn:hover:not(:disabled) {
  background: var(--teal-hover);
}

.send-btn:active:not(:disabled) {
  transform: translateY(1px);
}

.send-btn:disabled {
  background: #a7d6d1;
  box-shadow: none;
  opacity: 0.9;
}

.ask-box.is-busy .send-btn:disabled {
  background: var(--teal);
  opacity: 0.72;
}

.spinner {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 2px solid rgba(255, 255, 255, 0.38);
  border-top-color: #ffffff;
  animation: spin 0.7s linear infinite;
}

@media (max-width: 720px) {
  .ask-hint {
    display: none;
  }
  .ask-foot {
    justify-content: flex-end;
    padding-left: 12px;
  }
}
</style>
