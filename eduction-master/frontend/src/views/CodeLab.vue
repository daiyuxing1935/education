<template>
  <div class="code-lab-page">
    <!-- Header -->
    <div class="lab-header">
      <el-page-header @back="goBack" style="margin-bottom:12px">
        <template #content>
          <span>编程实验室 - {{ taskInfo ? taskInfo.title : '加载中...' }}</span>
          <el-tag size="small" style="margin-left:8px" type="success">
            Day {{ taskDay }}
          </el-tag>
        </template>
      </el-page-header>
    </div>

    <el-row :gutter="16" class="lab-body">
      <!-- 左侧：任务描述 -->
      <el-col :span="8">
        <el-card shadow="hover" class="task-panel">
          <template #header>
            <span><el-icon><Notebook /></el-icon> 编程任务</span>
          </template>

          <div v-if="taskInfo">
            <el-alert :title="taskInfo.knowledge" type="info" :closable="false" style="margin-bottom:12px" />

            <div class="task-section">
              <h4>任务描述</h4>
              <p>{{ taskInfo.description }}</p>
            </div>

            <el-divider />

            <div class="task-section">
              <h4>任务要求</h4>
              <ul>
                <li v-for="(req, i) in taskInfo.requirements" :key="i">{{ req }}</li>
              </ul>
            </div>

            <el-divider />

            <div class="task-section">
              <h4>测试用例</h4>
              <div v-for="(tc, i) in taskInfo.test_cases" :key="i" class="test-case-card">
                <div class="tc-header">
                  <el-tag :type="tcResultStyle(tc.name)" size="small" effect="dark">
                    {{ getTestStatus(tc.name) }}
                  </el-tag>
                  <strong style="margin-left:6px">{{ tc.name }}</strong>
                </div>
                <div class="tc-desc">{{ tc.description }}</div>
              </div>
            </div>

            <el-divider />

            <div class="task-section">
              <h4>任务上下文</h4>
              <el-tag type="warning" effect="plain">{{ taskInfo.task_context ? taskInfo.task_context.action : '' }}</el-tag>
            </div>
          </div>

          <el-skeleton v-else :rows="8" animated />
        </el-card>
      </el-col>

      <!-- 右侧：代码编辑器 + 结果 -->
      <el-col :span="16">
        <el-card shadow="hover" class="editor-panel">
          <template #header>
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span><el-icon><Edit /></el-icon> 代码编辑区 (Python)</span>
              <div style="display:flex;gap:8px">
                <el-button type="primary" @click="runCode" :loading="running">
                  <el-icon><VideoPlay /></el-icon> 运行代码
                </el-button>
                <el-button type="success" @click="runTests" :loading="testing">
                  <el-icon><Finished /></el-icon> 编译测试
                </el-button>
                <el-button @click="resetCode">
                  <el-icon><RefreshRight /></el-icon> 重置代码
                </el-button>
              </div>
            </div>
          </template>

          <!-- 代码编辑器 -->
          <div class="editor-wrapper">
            <textarea
              ref="editorRef"
              v-model="code"
              class="code-editor"
              spellcheck="false"
              @keydown="handleKeydown"
              placeholder="# 在这里编写你的 Python 代码..."
            ></textarea>
          </div>

          <!-- 编译失败的答案提示 -->
          <div v-if="result && !result.all_passed && !showAnswer" class="answer-prompt">
            <el-alert type="error" :closable="false" show-icon>
              <template #title>
                编译未全部通过 ({{ result.passed_count || 0 }}/{{ result.total_count || 0 }} 通过)
              </template>
              <div style="margin-top:8px;display:flex;gap:10px;align-items:center">
                <span>是否查看参考答案及详细解释？</span>
                <el-button type="primary" size="small" @click="viewAnswer">是，查看答案</el-button>
                <el-button size="small" @click="retryCompile">否，重新编译</el-button>
              </div>
            </el-alert>
          </div>

          <!-- 参考答案面板 -->
          <div v-if="showAnswer && answerData" class="answer-panel">
            <el-card>
              <template #header>
                <div style="display:flex;justify-content:space-between;align-items:center">
                  <span><el-icon><Document /></el-icon> 参考答案及逐行解释</span>
                  <el-button type="success" size="small" @click="applyAnswer">应用答案到编辑器</el-button>
                </div>
              </template>
              <div v-for="(exp, i) in answerData.explanations" :key="i" class="explanation-item">
                <div class="exp-line">
                  <span class="exp-line-num">{{ exp.line }}</span>
                  <code class="exp-code">{{ exp.code }}</code>
                </div>
                <div class="exp-text">
                  <el-icon color="#409EFF"><InfoFilled /></el-icon>
                  {{ exp.explanation }}
                </div>
              </div>
            </el-card>
          </div>

          <!-- 执行结果 -->
          <div v-if="result" class="result-panel">
            <el-divider />
            <div style="margin-bottom:12px;font-size:15px;font-weight:bold">
              <el-icon><DataLine /></el-icon> 执行结果
            </div>

            <!-- 编译状态 -->
            <div style="margin-bottom:12px">
              <el-tag :type="statusTagType" size="large" effect="dark">
                {{ statusText }}
              </el-tag>
              <span style="margin-left:8px;color:#909399" v-if="result.exit_code !== undefined">
                退出码: {{ result.exit_code }}
              </span>
            </div>

            <!-- 测试结果 -->
            <div v-if="result.test_results && result.test_results.length" class="test-results">
              <h4>测试结果</h4>
              <div v-for="(tr, i) in result.test_results" :key="i"
                   :class="['test-result-item', tr.status === 'passed' ? 'passed' : tr.status === 'warning' ? 'warning' : 'failed']">
                <div class="tr-header">
                  <el-icon v-if="tr.status === 'passed'" color="#67C23A"><CircleCheck /></el-icon>
                  <el-icon v-else-if="tr.status === 'warning'" color="#E6A23C"><WarningFilled /></el-icon>
                  <el-icon v-else color="#F56C6C"><CircleClose /></el-icon>
                  <strong>{{ tr.name }}</strong>
                  <span class="tr-desc"> - {{ tr.description }}</span>
                </div>
                <div class="tr-msg">{{ tr.message }}</div>
                <div v-if="tr.status === 'failed' && tr.expected" class="tr-compare">
                  <div class="tr-expected">期望输出: <code>{{ tr.expected }}</code></div>
                  <div class="tr-actual">实际输出: <code>{{ tr.actual }}</code></div>
                </div>
              </div>
            </div>

            <!-- 标准输出 -->
            <div v-if="result.stdout" class="output-block">
              <h4>标准输出</h4>
              <pre class="output stdout">{{ result.stdout }}</pre>
            </div>

            <!-- 错误输出 -->
            <div v-if="result.stderr" class="output-block">
              <h4>错误输出</h4>
              <pre class="output stderr">{{ result.stderr }}</pre>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { getCodeTask, executeCode, getCodeAnswer } from '../api/learning'
import { ElMessage } from 'element-plus'

const router = useRouter()
const route = useRoute()
const taskDay = parseInt(route.params.taskDay) || 1

const taskInfo = ref(null)
const code = ref('')
const starterCode = ref('')
const result = ref(null)
const running = ref(false)
const testing = ref(false)
const editorRef = ref(null)
const showAnswer = ref(false)
const answerData = ref(null)
const answerLoading = ref(false)

// Track test results per test case name
const testStatuses = ref({})

onMounted(async () => {
  try {
    const data = await getCodeTask(taskDay)
    taskInfo.value = data
    starterCode.value = data.starter_code || ''
    code.value = data.starter_code || ''
  } catch(e) {
    ElMessage.error('获取编程任务失败: ' + (e?.message || '请先生成学习路径'))
  }
})

const statusTagType = computed(() => {
  if (!result.value) return 'info'
  if (result.value.compile_status === 'success') return 'success'
  if (result.value.compile_status === 'timeout') return 'warning'
  return 'danger'
})

const statusText = computed(() => {
  if (!result.value) return ''
  if (result.value.compile_status === 'success') return '编译成功'
  if (result.value.compile_status === 'timeout') return '执行超时'
  return '编译失败'
})

function getTestStatus(name) {
  const s = testStatuses.value[name]
  if (s === 'passed') return 'success'
  if (s === 'failed') return 'danger'
  if (s === 'warning') return 'warning'
  return 'info'
}

function tcResultStyle(name) {
  const s = testStatuses.value[name]
  if (s === 'passed') return 'success'
  if (s === 'failed') return 'danger'
  if (s === 'warning') return 'warning'
  return 'info'
}

async function runCode() {
  if (!code.value.trim()) {
    ElMessage.warning('请先编写代码')
    return
  }
  running.value = true
  result.value = null
  testStatuses.value = {}
  showAnswer.value = false
  answerData.value = null
  try {
    const res = await executeCode({ task_day: taskDay, code: code.value })
    result.value = res
    updateTestStatuses(res)
    if (res.compile_status === 'success') {
      ElMessage.success('代码运行成功')
    } else {
      ElMessage.warning('代码运行有误，请查看输出')
    }
  } catch(e) {
    ElMessage.error('执行失败: ' + (e?.message || ''))
  } finally {
    running.value = false
  }
}

async function runTests() {
  if (!code.value.trim()) {
    ElMessage.warning('请先编写代码')
    return
  }
  testing.value = true
  result.value = null
  testStatuses.value = {}
  showAnswer.value = false
  answerData.value = null
  try {
    const res = await executeCode({ task_day: taskDay, code: code.value })
    result.value = res
    updateTestStatuses(res)
    const passed = res.test_results?.filter(t => t.status === 'passed').length || 0
    const total = res.test_results?.length || 0
    if (res.all_passed) {
      ElMessage.success(`全部 ${total} 项测试通过！`)
    } else {
      ElMessage.warning(`${passed}/${total} 项测试通过`)
    }
  } catch(e) {
    ElMessage.error('测试失败: ' + (e?.message || ''))
  } finally {
    testing.value = false
  }
}

function updateTestStatuses(res) {
  if (res.test_results) {
    for (const tr of res.test_results) {
      testStatuses.value[tr.name] = tr.status
    }
  }
}

function resetCode() {
  code.value = starterCode.value
  result.value = null
  testStatuses.value = {}
  showAnswer.value = false
  answerData.value = null
  ElMessage.info('代码已重置')
}

function handleKeydown(e) {
  // Tab key support
  if (e.key === 'Tab') {
    e.preventDefault()
    const ta = editorRef.value
    if (!ta) return
    const start = ta.selectionStart
    const end = ta.selectionEnd
    code.value = code.value.substring(0, start) + '    ' + code.value.substring(end)
    // Set cursor position after tab
    setTimeout(() => {
      ta.selectionStart = ta.selectionEnd = start + 4
    }, 0)
  }
}

async function viewAnswer() {
  answerLoading.value = true
  showAnswer.value = true
  try {
    const data = await getCodeAnswer(taskDay)
    answerData.value = data
  } catch(e) {
    ElMessage.error('获取答案失败: ' + (e?.message || ''))
    showAnswer.value = false
  } finally {
    answerLoading.value = false
  }
}

function retryCompile() {
  showAnswer.value = false
  answerData.value = null
  // Re-run the tests
  runTests()
}

function applyAnswer() {
  if (answerData.value?.answer_code) {
    code.value = answerData.value.answer_code
    ElMessage.success('答案已应用到编辑器，可点击编译测试验证')
  }
}

function goBack() {
  router.push('/learning-path')
}
</script>

<style scoped>
.code-lab-page {
  max-width: 1400px;
  margin: 0 auto;
}
.lab-header {
  margin-bottom: 12px;
}
.lab-body {
  margin: 0 !important;
}
.task-panel {
  height: calc(100vh - 140px);
  overflow-y: auto;
}
.task-section h4 {
  font-size: 14px;
  margin-bottom: 8px;
  color: #303133;
}
.task-section p,
.task-section li {
  font-size: 13px;
  color: #606266;
  line-height: 1.7;
}
.test-case-card {
  padding: 10px 12px;
  margin-bottom: 8px;
  background: #fafafa;
  border-radius: 6px;
  border: 1px solid #f0f0f0;
}
.tc-header {
  display: flex;
  align-items: center;
  margin-bottom: 4px;
}
.tc-desc {
  font-size: 12px;
  color: #909399;
  margin-left: 26px;
}
.editor-panel {
  height: calc(100vh - 140px);
  display: flex;
  flex-direction: column;
}
.editor-wrapper {
  flex: 1;
  min-height: 350px;
}
.code-editor {
  width: 100%;
  height: 100%;
  min-height: 350px;
  border: 1px solid #e0e0e0;
  border-radius: 6px;
  padding: 14px 16px;
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', 'Monaco', monospace;
  font-size: 14px;
  line-height: 1.6;
  resize: none;
  outline: none;
  background: #1e1e1e;
  color: #d4d4d4;
  tab-size: 4;
}
.code-editor:focus {
  border-color: #409EFF;
}
.code-editor::placeholder {
  color: #6a6a6a;
}
.result-panel {
  margin-top: 8px;
}
.result-panel h4 {
  font-size: 13px;
  margin-bottom: 8px;
  color: #303133;
}
.test-result-item {
  padding: 10px 12px;
  margin-bottom: 6px;
  border-radius: 6px;
  border-left: 4px solid #e0e0e0;
}
.test-result-item.passed {
  border-left-color: #67C23A;
  background: #f0faf4;
}
.test-result-item.failed {
  border-left-color: #F56C6C;
  background: #fef0f0;
}
.test-result-item.warning {
  border-left-color: #E6A23C;
  background: #fef9f0;
}
.tr-header {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 13px;
}
.tr-desc {
  color: #909399;
  font-size: 12px;
}
.tr-msg {
  margin-top: 4px;
  margin-left: 20px;
  font-size: 12px;
  color: #606266;
}
.tr-compare {
  margin: 6px 0 0 20px;
  font-size: 12px;
}
.tr-expected {
  color: #67C23A;
  margin-bottom: 2px;
}
.tr-expected code {
  background: #f0faf4;
  padding: 2px 6px;
  border-radius: 3px;
  font-family: 'Consolas', monospace;
}
.tr-actual {
  color: #F56C6C;
}
.tr-actual code {
  background: #fef0f0;
  padding: 2px 6px;
  border-radius: 3px;
  font-family: 'Consolas', monospace;
}
.output-block {
  margin-top: 12px;
}
.output {
  padding: 12px;
  border-radius: 6px;
  font-family: 'Consolas', monospace;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 200px;
  overflow-y: auto;
}
.output.stdout {
  background: #f5f7fa;
  color: #303133;
  border: 1px solid #e8e8e8;
}
.output.stderr {
  background: #fef0f0;
  color: #F56C6C;
  border: 1px solid #fde2e2;
}
.answer-prompt {
  margin-top: 12px;
}
.answer-panel {
  margin-top: 12px;
  max-height: 500px;
  overflow-y: auto;
}
.explanation-item {
  padding: 8px 0;
  border-bottom: 1px solid #f5f5f5;
}
.explanation-item:last-child {
  border-bottom: none;
}
.exp-line {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 4px;
}
.exp-line-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 22px;
  font-size: 11px;
  color: #909399;
  background: #f0f0f0;
  border-radius: 4px;
  flex-shrink: 0;
}
.exp-code {
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
  font-size: 13px;
  background: #f5f7fa;
  padding: 2px 8px;
  border-radius: 4px;
  color: #303133;
  white-space: pre-wrap;
  word-break: break-all;
}
.exp-text {
  margin-left: 32px;
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
  display: flex;
  align-items: flex-start;
  gap: 6px;
}
</style>
