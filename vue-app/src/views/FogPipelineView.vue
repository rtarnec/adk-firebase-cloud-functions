<template>
  <div class="fog-pipeline">
    <h1>Fog Index Pipeline</h1>
    <p class="subtitle">
      Writing with automatic Gunning Fog Index control (target: 12–14).
      The agent writes, then a loop checks and rewrites until the target is reached.
    </p>

    <div class="input-section">
      <label for="topic">Text topic:</label>
      <textarea
        id="topic"
        v-model="topic"
        :disabled="isLoading"
        rows="3"
        placeholder="E.g.: Write an article about artificial intelligence in modern medicine"
        @keydown.ctrl.enter="handleSubmit"
      />
      <button @click="handleSubmit" :disabled="isLoading || !topic.trim()">
        {{ isLoading ? 'Pipeline running…' : 'Run pipeline' }}
      </button>
    </div>

    <p v-if="error" class="error">{{ error }}</p>

    <div v-if="isLoading" class="loading">
      <div class="spinner" />
      <p>The pipeline is running — writing, computing the Fog Index, rewriting if needed…</p>
    </div>

    <div v-if="fogHistory && fogHistory.length" class="history-section">
      <div class="loop-summary" :class="fogHistory.length > 1 ? 'looped' : 'no-loop'">
        <template v-if="fogHistory.length === 1">
          ✅ <strong>No loop needed</strong> — text was on target on the first try.
        </template>
        <template v-else>
          🔄 <strong>{{ fogHistory.length }} iterations</strong> — the pipeline looped {{ fogHistory.length - 1 }} time{{ fogHistory.length - 1 > 1 ? 's' : '' }} before reaching the target.
        </template>
      </div>
      <h2>Pipeline iterations</h2>
      <table class="history-table">
        <thead>
          <tr>
            <th>#</th>
            <th>Fog Index</th>
            <th>Status</th>
            <th>Feedback</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in fogHistory" :key="row.iteration" :class="{ 'row-ok': row.in_range }">
            <td>{{ row.iteration }}</td>
            <td>{{ row.fog_index.toFixed(1) }}</td>
            <td>{{ row.in_range ? '✓ On target' : '✗ Off target' }}</td>
            <td>{{ row.in_range ? '—' : row.hint }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="result" class="result-section">
      <h2>Validated text</h2>
      <div class="result-text">{{ result }}</div>
      <button @click="handleReset" class="btn-secondary">New topic</button>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { agentService } from '@/services/agentService'

const topic = ref('')
const result = ref(null)
const fogHistory = ref(null)
const isLoading = ref(false)
const error = ref(null)

async function handleSubmit() {
  const message = topic.value.trim()
  if (!message || isLoading.value) return

  error.value = null
  result.value = null
  isLoading.value = true

  try {
    const data = await agentService.runAgent('fog_loop_pipeline', message)
    result.value = data.response
    fogHistory.value = data.fogHistory || null
  } catch (err) {
    const msg = err?.message ?? 'Unknown error'
    error.value = msg.includes('RESOURCE_EXHAUSTED') || msg.includes('429')
      ? '⚠️ Gemini API quota exceeded (free tier: 20 req/day). Please wait a few minutes and try again, or enable billing on your Google AI project.'
      : msg
  } finally {
    isLoading.value = false
  }
}

function handleReset() {
  topic.value = ''
  result.value = null
  fogHistory.value = null
  error.value = null
}
</script>

<style scoped>
.fog-pipeline {
  max-width: 760px;
  margin: 0 auto;
  padding: 24px;
}

h1 {
  margin-bottom: 4px;
}

.subtitle {
  color: #666;
  margin-bottom: 24px;
  margin-top: 60px;
  font-size: 0.95rem;
}

.input-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 16px;
}

.input-section label {
  font-weight: 600;
}

.input-section textarea {
  padding: 10px;
  border: 1px solid #ccc;
  border-radius: 6px;
  font-size: 1rem;
  resize: vertical;
  font-family: inherit;
}

.input-section button {
  align-self: flex-start;
  padding: 10px 24px;
  background: #1a73e8;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 1rem;
  cursor: pointer;
}

.input-section button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.error {
  color: #d93025;
  background: #fce8e6;
  padding: 10px 14px;
  border-radius: 6px;
}

.loading {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px;
  background: #e8f0fe;
  border-radius: 8px;
  margin-bottom: 16px;
}

.spinner {
  width: 24px;
  height: 24px;
  border: 3px solid #1a73e8;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.result-section {
  margin-top: 24px;
}

.history-section {
  margin-top: 24px;
}

.loop-summary {
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 1rem;
  margin-bottom: 16px;
}

.loop-summary.no-loop {
  background: #e6f4ea;
  border: 1px solid #34a853;
  color: #1e7e34;
}

.loop-summary.looped {
  background: #fef7e0;
  border: 1px solid #f9ab00;
  color: #7a5900;
}

.history-section h2 {
  margin-bottom: 12px;
}

.history-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.95rem;
}

.history-table th,
.history-table td {
  border: 1px solid #dadce0;
  padding: 8px 12px;
  text-align: left;
}

.history-table th {
  background: #f1f3f4;
  font-weight: 600;
}

.history-table .row-ok {
  background: #e6f4ea;
}

.result-section h2 {
  margin-bottom: 12px;
}

.result-text {
  background: #f8f9fa;
  border: 1px solid #dadce0;
  border-radius: 8px;
  padding: 20px;
  white-space: pre-wrap;
  line-height: 1.7;
  font-size: 1rem;
  margin-bottom: 16px;
}

.btn-secondary {
  padding: 8px 20px;
  background: white;
  color: #1a73e8;
  border: 1px solid #1a73e8;
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.9rem;
}

.btn-secondary:hover {
  background: #e8f0fe;
}
</style>
