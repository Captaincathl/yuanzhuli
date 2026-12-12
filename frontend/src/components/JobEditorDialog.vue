<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { messageOf } from '@/api/errors'
import { JOB_STATUSES, JOB_STATUS_LABELS, createJob, parseJd, patchJob } from '@/api/jobs'
import type { Job, JobStatus } from '@/api/types'

const props = defineProps<{ modelValue: boolean; job: Job | null }>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  saved: []
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const form = reactive({
  company: '',
  title: '',
  status: 'todo' as JobStatus,
  jdText: '',
  keywordsText: '',
  responsibilitiesText: '',
  requirementsText: '',
})

const parsing = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const degradedReason = ref('')
const maskedText = ref('')

const title = computed(() => (props.job ? '编辑岗位档案' : '新建岗位档案'))
const canSave = computed(
  () => Boolean(form.company.trim() && form.title.trim()) && !saving.value,
)

watch(
  () => [props.modelValue, props.job] as const,
  ([open]) => {
    if (open) reset()
  },
)

function reset(): void {
  const job = props.job
  form.company = job?.company ?? ''
  form.title = job?.title ?? ''
  form.status = job?.status ?? 'todo'
  form.jdText = job?.jd_text ?? ''
  form.keywordsText = job?.keywords.join('、') ?? ''
  form.responsibilitiesText = job?.responsibilities.join('\n') ?? ''
  form.requirementsText = job?.requirements.join('\n') ?? ''
  error.value = ''
  notice.value = ''
  degradedReason.value = ''
  maskedText.value = ''
}

function splitList(text: string): string[] {
  const seen = new Set<string>()
  const items: string[] = []
  for (const raw of text.split(/[,，、;；\n]+/)) {
    const item = raw.trim()
    if (item && !seen.has(item)) {
      seen.add(item)
      items.push(item)
    }
  }
  return items
}

function splitLines(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .filter((line, index, all) => all.indexOf(line) === index)
}

async function runParse(): Promise<void> {
  const text = form.jdText.trim()
  if (!text) {
    error.value = '先把 JD 文本粘贴进来'
    return
  }
  parsing.value = true
  error.value = ''
  notice.value = ''
  degradedReason.value = ''
  try {
    const draft = await parseJd(text)
    if (draft.company) form.company = draft.company
    if (draft.title) form.title = draft.title
    form.responsibilitiesText = draft.responsibilities.join('\n')
    form.requirementsText = draft.requirements.join('\n')
    form.keywordsText = draft.keywords.join('、')
    maskedText.value = draft.masked_text
    degradedReason.value = draft.degraded
      ? (draft.error ?? '模型暂时不可用，可以先手动填写')
      : ''
    notice.value = draft.degraded ? '' : '已解析成草稿，确认或修改后保存。'
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    parsing.value = false
  }
}

async function save(): Promise<void> {
  if (!canSave.value) {
    error.value = '公司和岗位名都要填'
    return
  }
  const responsibilities = splitLines(form.responsibilitiesText)
  const requirements = splitLines(form.requirementsText)
  const keywords = splitList(form.keywordsText)
  if (responsibilities.length > 20 || requirements.length > 20) {
    error.value = '职责和要求最多各 20 条'
    return
  }
  if ([...responsibilities, ...requirements].some((item) => item.length > 300)) {
    error.value = '每条职责或要求最多 300 字'
    return
  }
  if (keywords.length > 20) {
    error.value = '关键词最多 20 个'
    return
  }
  if (keywords.some((item) => item.length > 30)) {
    error.value = '每个关键词最多 30 字'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const payload = {
      company: form.company.trim(),
      title: form.title.trim(),
      status: form.status,
      jd_text: form.jdText.trim() || null,
      jd_parsed: {
        responsibilities,
        requirements,
        keywords,
      },
    }
    if (props.job) {
      await patchJob(props.job.id, payload)
    } else {
      await createJob(payload)
    }
    emit('saved')
    visible.value = false
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="resume-dialog job-dialog"
    :title="title"
    width="700px"
    top="5vh"
    :close-on-click-modal="false"
  >
    <div class="job-form">
      <div class="form-grid">
        <label>
          <span>公司</span>
          <el-input v-model="form.company" class="paper-input" maxlength="80" placeholder="北京字节跳动科技有限公司" />
        </label>
        <label>
          <span>岗位名</span>
          <el-input v-model="form.title" class="paper-input" maxlength="80" placeholder="后端工程师" />
        </label>
        <label>
          <span>投递状态</span>
          <select v-model="form.status" class="status-select">
            <option v-for="status in JOB_STATUSES" :key="status" :value="status">
              {{ JOB_STATUS_LABELS[status] }}
            </option>
          </select>
        </label>
      </div>

      <label class="field-block">
        <span>JD 原文（先脱敏，再发给模型）</span>
        <el-input
          v-model="form.jdText"
          class="paper-input"
          type="textarea"
          :rows="7"
          resize="vertical"
          maxlength="20000"
          placeholder="把岗位描述原文粘贴进来，解析后可以逐项修改。"
        />
      </label>

      <div class="parse-row">
        <p class="fine">
          公司名默认以 [公司_1] 发送；JD 原文加密保存在本机，解析时发送的是脱敏后的文本。
        </p>
        <button class="btn-primary parse-button" type="button" :disabled="parsing" @click="runParse">
          <span>{{ parsing ? '解析中…' : '解析 JD 为草稿' }}</span><span>→</span>
        </button>
      </div>

      <p v-if="degradedReason" class="degraded-note">{{ degradedReason }}</p>
      <p v-if="notice" class="parse-notice">{{ notice }}</p>

      <details v-if="maskedText" class="masked-preview">
        <summary>将发送给模型的内容（已脱敏）</summary>
        <pre>{{ maskedText }}</pre>
      </details>

      <label class="field-block">
        <span>关键词（用逗号、顿号或换行分隔）</span>
        <el-input
          v-model="form.keywordsText"
          class="paper-input"
          maxlength="600"
          placeholder="Go、MySQL、分布式、高并发"
        />
      </label>

      <div class="form-grid two">
        <label>
          <span>职责（每行一条）</span>
          <el-input
            v-model="form.responsibilitiesText"
            class="paper-input"
            type="textarea"
            :rows="4"
            maxlength="6000"
          />
        </label>
        <label>
          <span>要求（每行一条）</span>
          <el-input
            v-model="form.requirementsText"
            class="paper-input"
            type="textarea"
            :rows="4"
            maxlength="6000"
          />
        </label>
      </div>

      <p v-if="error" class="form-error form-error-gap">{{ error }}</p>
    </div>

    <template #footer>
      <button class="text-button" type="button" @click="visible = false">取消</button>
      <button class="btn-primary dialog-save" type="button" :disabled="!canSave" @click="save">
        <span>{{ saving ? '保存中…' : '保存岗位' }}</span>
      </button>
    </template>
  </el-dialog>
</template>

<style scoped>
.job-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 16px;
}

.form-grid.two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.form-grid label > span,
.field-block > span {
  display: block;
  margin-bottom: 6px;
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.14em;
}

.field-block {
  display: block;
}

.status-select {
  width: 100%;
  padding: 10px 14px;
  border: 1px solid var(--rule);
  border-radius: 0;
  background: #fffefb;
  color: var(--ink);
  font: inherit;
  outline: none;
}

.status-select:focus {
  border-color: var(--ink);
}

.parse-row {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
}

.parse-row .fine {
  max-width: 340px;
}

.parse-button {
  width: auto;
  min-width: 176px;
  padding: 10px 16px;
  gap: 16px;
}

.degraded-note {
  margin: 0;
  padding: 10px 14px;
  border: 1px dashed var(--accent);
  color: var(--accent);
  font-size: 12.5px;
}

.parse-notice {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
}

.masked-preview {
  padding: 10px 14px;
  border: 1px dashed var(--rule);
  background: var(--card);
}

.masked-preview summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 12px;
}

.masked-preview pre {
  max-height: 160px;
  margin: 10px 0 0;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.form-error-gap {
  margin-top: 4px;
}

@media (max-width: 860px) {
  .form-grid,
  .form-grid.two {
    grid-template-columns: minmax(0, 1fr);
  }

  .parse-row {
    flex-direction: column;
    align-items: stretch;
  }

  .parse-button {
    width: 100%;
  }
}
</style>
