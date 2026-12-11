<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { messageOf } from '@/api/errors'
import {
  emptyParsed,
  hasParsedContent,
  normalizeParsed,
  parseResume,
  splitSkills,
} from '@/api/resumeContent'
import { patchResume } from '@/api/resumes'
import type { Resume, ResumeParsed, ResumeProject } from '@/api/types'

const props = defineProps<{ modelValue: boolean; resume: Resume | null }>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  saved: []
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const draft = ref<ResumeParsed>(emptyParsed())
const skillsText = ref('')
const rawText = ref('')
const maskedText = ref('')
const showSource = ref(true)
const parsing = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const degradedReason = ref('')

const title = computed(() => (props.resume ? `「${props.resume.name}」的结构化内容` : '结构化内容'))
const canSave = computed(() => hasParsedContent(draft.value) && !saving.value)

watch(
  () => [props.modelValue, props.resume] as const,
  ([open]) => {
    if (open) reset()
  },
)

function reset(): void {
  const resume = props.resume
  draft.value = normalizeParsed(resume?.parsed)
  skillsText.value = draft.value.skills.join('、')
  rawText.value = ''
  maskedText.value = ''
  error.value = ''
  notice.value = ''
  degradedReason.value = ''
  showSource.value = !hasParsedContent(resume?.parsed)
}

async function runParse(): Promise<void> {
  if (!props.resume) return
  const text = rawText.value.trim()
  if (!text) {
    error.value = '先把简历原文粘贴进来'
    return
  }
  parsing.value = true
  error.value = ''
  notice.value = ''
  degradedReason.value = ''
  try {
    const result = await parseResume(props.resume.id, text)
    draft.value = normalizeParsed(result.parsed)
    skillsText.value = draft.value.skills.join('、')
    maskedText.value = result.masked_text
    degradedReason.value = result.degraded
      ? (result.error ?? '模型暂时不可用，可以先手动填写')
      : ''
    notice.value = result.cached ? '这段原文之前解析过，已直接复用，没有再次外发。' : ''
    showSource.value = false
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    parsing.value = false
  }
}

async function save(): Promise<void> {
  if (!props.resume) return
  saving.value = true
  error.value = ''
  try {
    const payload: ResumeParsed = { ...draft.value, skills: splitSkills(skillsText.value) }
    await patchResume(props.resume.id, { parsed: payload })
    emit('saved')
    visible.value = false
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    saving.value = false
  }
}

function addProject(): void {
  if (draft.value.projects.length >= 20) return
  draft.value.projects.push({ name: '', role: '', period: '', summary: '', highlights: [] })
}

function removeProject(index: number): void {
  draft.value.projects.splice(index, 1)
}

function highlightsText(item: ResumeProject): string {
  return item.highlights.join('\n')
}

function setHighlights(item: ResumeProject, value: string): void {
  item.highlights = value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .slice(0, 10)
}

function addExperience(): void {
  if (draft.value.experience.length >= 20) return
  draft.value.experience.push({ company: '', title: '', period: '', summary: '' })
}

function removeExperience(index: number): void {
  draft.value.experience.splice(index, 1)
}

function addEducation(): void {
  if (draft.value.education.length >= 10) return
  draft.value.education.push({ school: '', major: '', degree: '', period: '' })
}

function removeEducation(index: number): void {
  draft.value.education.splice(index, 1)
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="resume-dialog content-dialog"
    :title="title"
    width="760px"
    top="4vh"
    :close-on-click-modal="false"
  >
    <div class="content-body">
      <div v-if="showSource" class="source-block">
        <label class="field-label" for="resume-raw">粘贴简历原文（先脱敏，再发给模型）</label>
        <el-input
          id="resume-raw"
          v-model="rawText"
          class="paper-input paper-textarea"
          type="textarea"
          :rows="8"
          resize="vertical"
          placeholder="把你的简历全文粘贴进来，解析结果会先变成可编辑的草稿。"
        />
        <div class="source-actions">
          <p class="fine">
            手机、邮箱、身份证、银行卡会整体替换；姓名、公司、学校会换成 [姓名_1] 这类占位符。
            原文加密保存在本机，不会整段发给模型。
          </p>
          <button class="btn-primary parse-button" type="button" :disabled="parsing" @click="runParse">
            <span>{{ parsing ? '解析中…' : '解析为结构化草稿' }}</span><span>→</span>
          </button>
        </div>
      </div>
      <p v-else class="source-toggle">
        <button class="text-button" type="button" @click="showSource = true">换一份原文重新解析</button>
        <span class="fine">重新解析会覆盖当前草稿。</span>
      </p>

      <p v-if="degradedReason" class="degraded-note">{{ degradedReason }}</p>
      <p v-if="notice" class="parse-notice">{{ notice }}</p>

      <details v-if="maskedText" class="masked-preview">
        <summary>将发送给模型的内容（已脱敏）</summary>
        <pre>{{ maskedText }}</pre>
      </details>

      <section class="content-section">
        <h3>基本信息</h3>
        <div class="content-grid">
          <label>
            <span>姓名</span>
            <el-input v-model="draft.basics.name" class="paper-input" maxlength="40" />
          </label>
          <label>
            <span>职位 / 方向</span>
            <el-input v-model="draft.basics.title" class="paper-input" maxlength="80" />
          </label>
          <label>
            <span>工作年限</span>
            <el-input-number
              v-model="draft.basics.years"
              class="paper-number"
              :min="0"
              :max="60"
              controls-position="right"
            />
          </label>
          <label>
            <span>城市</span>
            <el-input v-model="draft.basics.location" class="paper-input" maxlength="40" />
          </label>
          <label>
            <span>手机</span>
            <el-input v-model="draft.basics.phone" class="paper-input" maxlength="40" />
          </label>
          <label>
            <span>邮箱</span>
            <el-input v-model="draft.basics.email" class="paper-input" maxlength="120" />
          </label>
        </div>
      </section>

      <section class="content-section">
        <h3>自我介绍</h3>
        <el-input
          v-model="draft.summary"
          class="paper-input"
          type="textarea"
          :rows="3"
          resize="vertical"
          maxlength="2000"
        />
      </section>

      <section class="content-section">
        <h3>技能</h3>
        <el-input
          v-model="skillsText"
          class="paper-input"
          maxlength="1200"
          placeholder="用逗号、顿号或换行分隔，例如 Python、Go、SQLite"
        />
      </section>

      <section class="content-section">
        <div class="section-head">
          <h3>项目</h3>
          <button class="text-button" type="button" @click="addProject">＋ 添加项目</button>
        </div>
        <p v-if="!draft.projects.length" class="fine">暂无项目；解析或手动添加都可以。</p>
        <div v-for="(item, index) in draft.projects" :key="`project-${index}`" class="content-item">
          <div class="content-item-head">
            <span>项目 {{ String(index + 1).padStart(2, '0') }}</span>
            <button class="text-button" type="button" @click="removeProject(index)">删除</button>
          </div>
          <div class="item-grid">
            <label>
              <span>项目名</span>
              <el-input v-model="item.name" class="paper-input" maxlength="40" />
            </label>
            <label>
              <span>角色</span>
              <el-input v-model="item.role" class="paper-input" maxlength="40" />
            </label>
            <label>
              <span>时间</span>
              <el-input v-model="item.period" class="paper-input" maxlength="40" />
            </label>
            <label class="wide">
              <span>描述</span>
              <el-input
                v-model="item.summary"
                class="paper-input"
                type="textarea"
                :rows="2"
                maxlength="1000"
              />
            </label>
            <label class="wide">
              <span>亮点（每行一条，最多 10 条）</span>
              <el-input
                :model-value="highlightsText(item)"
                class="paper-input"
                type="textarea"
                :rows="2"
                @update:model-value="setHighlights(item, $event)"
              />
            </label>
          </div>
        </div>
      </section>

      <section class="content-section">
        <div class="section-head">
          <h3>工作经历</h3>
          <button class="text-button" type="button" @click="addExperience">＋ 添加经历</button>
        </div>
        <p v-if="!draft.experience.length" class="fine">暂无工作经历。</p>
        <div
          v-for="(item, index) in draft.experience"
          :key="`experience-${index}`"
          class="content-item"
        >
          <div class="content-item-head">
            <span>经历 {{ String(index + 1).padStart(2, '0') }}</span>
            <button class="text-button" type="button" @click="removeExperience(index)">删除</button>
          </div>
          <div class="item-grid">
            <label>
              <span>公司</span>
              <el-input v-model="item.company" class="paper-input" maxlength="80" />
            </label>
            <label>
              <span>职位</span>
              <el-input v-model="item.title" class="paper-input" maxlength="80" />
            </label>
            <label>
              <span>时间</span>
              <el-input v-model="item.period" class="paper-input" maxlength="40" />
            </label>
            <label class="wide">
              <span>描述</span>
              <el-input
                v-model="item.summary"
                class="paper-input"
                type="textarea"
                :rows="2"
                maxlength="1000"
              />
            </label>
          </div>
        </div>
      </section>

      <section class="content-section">
        <div class="section-head">
          <h3>教育</h3>
          <button class="text-button" type="button" @click="addEducation">＋ 添加教育</button>
        </div>
        <p v-if="!draft.education.length" class="fine">暂无教育经历。</p>
        <div v-for="(item, index) in draft.education" :key="`education-${index}`" class="content-item">
          <div class="content-item-head">
            <span>教育 {{ String(index + 1).padStart(2, '0') }}</span>
            <button class="text-button" type="button" @click="removeEducation(index)">删除</button>
          </div>
          <div class="item-grid">
            <label>
              <span>学校</span>
              <el-input v-model="item.school" class="paper-input" maxlength="80" />
            </label>
            <label>
              <span>专业</span>
              <el-input v-model="item.major" class="paper-input" maxlength="40" />
            </label>
            <label>
              <span>学历</span>
              <el-input v-model="item.degree" class="paper-input" maxlength="20" />
            </label>
            <label>
              <span>时间</span>
              <el-input v-model="item.period" class="paper-input" maxlength="40" />
            </label>
          </div>
        </div>
      </section>

      <p v-if="error" class="form-error content-error">{{ error }}</p>
    </div>

    <template #footer>
      <button class="text-button" type="button" @click="visible = false">取消</button>
      <button
        class="btn-primary dialog-save"
        type="button"
        :disabled="!canSave"
        @click="save"
      >
        <span>{{ saving ? '保存中…' : '保存到档案' }}</span>
      </button>
    </template>
  </el-dialog>
</template>

<style scoped>
.content-body {
  padding-right: 4px;
}

.content-section {
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid var(--rule);
}

.content-section:first-of-type {
  margin-top: 8px;
  padding-top: 0;
  border-top: 0;
}

.content-section h3 {
  margin: 0 0 14px;
  font-family: var(--serif);
  font-size: 18px;
  font-weight: 500;
}

.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
}

.content-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 18px;
}

.content-grid label > span,
.item-grid label > span {
  display: block;
  margin-bottom: 6px;
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: var(--faint);
}

.item-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px 16px;
}

.item-grid .wide {
  grid-column: 1 / -1;
}

.content-item {
  margin-top: 14px;
  padding: 14px 16px;
  border: 1px solid var(--rule);
  background: #fffefb;
}

.content-item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: var(--faint);
}

.source-actions {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  margin-top: 12px;
}

.source-actions .fine {
  max-width: 380px;
}

.parse-button {
  width: auto;
  min-width: 190px;
  padding: 10px 16px;
  gap: 18px;
}

.source-toggle {
  display: flex;
  gap: 12px;
  align-items: baseline;
  margin: 6px 0 0;
}

.degraded-note {
  margin: 14px 0 0;
  padding: 10px 14px;
  border: 1px dashed var(--accent);
  color: var(--accent);
  font-size: 12.5px;
}

.parse-notice {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 12.5px;
}

.masked-preview {
  margin-top: 14px;
  padding: 10px 14px;
  border: 1px dashed var(--rule);
  background: var(--card);
}

.masked-preview summary {
  cursor: pointer;
  font-size: 12px;
  color: var(--muted);
}

.masked-preview pre {
  max-height: 180px;
  margin: 10px 0 0;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.content-error {
  margin-top: 16px;
}

.paper-number {
  width: 100%;
}

@media (max-width: 860px) {
  .content-grid,
  .item-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .source-actions {
    flex-direction: column;
    align-items: stretch;
  }

  .parse-button {
    width: 100%;
  }
}
</style>
