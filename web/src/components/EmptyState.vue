<script setup lang="ts">
defineProps<{
  samples: string[]
}>()

const emit = defineEmits<{
  (e: 'pick', question: string): void
}>()
</script>

<template>
  <section class="empty" aria-label="开始提问">
    <h1 class="empty-title">用大白话，问你的数据</h1>
    <p class="empty-sub">数据已就绪，直接提问，就能拿到 SQL、图表和结论。</p>
    <div v-if="samples.length" class="chips">
      <button
        v-for="s in samples"
        :key="s"
        type="button"
        class="chip"
        @click="emit('pick', s)"
      >
        {{ s }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.empty {
  max-width: 760px;
  margin: 0 auto;
  padding: 34px 0 26px;
  text-align: center;
}

.empty-title {
  font-size: 32px;
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: -0.01em;
  color: var(--text);
}

.empty-sub {
  margin-top: 10px;
  font-size: 15px;
  line-height: 1.7;
  color: var(--muted);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 24px;
}

.chip {
  padding: 8px 15px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: #ffffff;
  font-size: 13.5px;
  line-height: 1.4;
  color: var(--text-soft);
  box-shadow: var(--shadow-xs);
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background-color 0.15s ease,
    transform 0.15s ease;
}

.chip:hover {
  border-color: var(--teal-line);
  background: var(--teal-soft);
  color: var(--teal-hover);
  transform: translateY(-1px);
}

.chip:active {
  transform: translateY(0);
}

@media (max-width: 720px) {
  .empty {
    padding: 20px 0 18px;
  }
  .empty-title {
    font-size: 26px;
  }
}
</style>
