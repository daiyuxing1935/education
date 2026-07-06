<template>
  <div class="qa-page">
    <el-row :gutter="20" style="height: calc(100vh - 140px)">
      <el-col :span="16">
        <el-card shadow="hover" class="chat-card">
          <template #header><div class="page-title"><el-icon><ChatDotRound /></el-icon> AI智能体学科专属答疑</div></template>
          <div class="chat-messages" ref="chatBox">
            <div v-if="messages.length === 0" class="welcome-msg">
              <el-icon :size="48" color="#409EFF"><Cpu /></el-icon>
              <h3>AI智能体学科智能答疑助手</h3>
              <p>专注于AI智能体学科：基础概念、大模型原理、提示词工程、框架开发、算法逻辑、多智能体应用</p>
              <div class="quick-questions">
                <el-tag v-for="q in quickQuestions" :key="q" @click="quickAsk(q)" class="quick-tag">{{ q }}</el-tag>
              </div>
            </div>
            <div v-for="(msg, idx) in messages" :key="idx" :class="['message', msg.role]">
              <div class="msg-avatar"><el-icon :size="24"><component :is="msg.role === 'user' ? 'UserFilled' : 'Cpu'" /></el-icon></div>
              <div class="msg-content" v-html="renderMarkdown(msg.content)"></div>
            </div>
          </div>
          <div class="chat-input">
            <div class="input-options">
              <el-select v-model="questionType" size="small" style="width:120px">
                <el-option label="文本提问" value="text" />
                <el-option label="代码调试" value="code" />
                <el-option label="算法推导" value="algorithm" />
              </el-select>
              <el-select v-model="explanationLevel" size="small" style="width:120px;margin-left:8px">
                <el-option label="入门讲解" value="beginner" />
                <el-option label="标准推导" value="standard" />
                <el-option label="拔高拓展" value="advanced" />
              </el-select>
            </div>
            <el-input v-model="inputText" placeholder="输入AI智能体学科相关问题..." @keyup.enter="sendMessage" size="large" class="text-input" :disabled="sending" />
            <el-button v-if="!sending" type="primary" size="large" @click="sendMessage" :disabled="!inputText.trim()">
              <el-icon><Promotion /></el-icon> 提问
            </el-button>
            <el-button v-else type="danger" size="large" @click="stopStreaming">
              <el-icon><CircleClose /></el-icon> 停止生成
            </el-button>
          </div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="hover">
          <template #header><el-icon><Clock /></el-icon> 问答历史</template>
          <div class="history-list">
            <div v-for="h in history" :key="h.id" class="history-item" @click="loadHistory(h)">
              <div class="h-question">{{ h.question.slice(0, 40) }}{{ h.question.length > 40 ? '...' : '' }}</div>
              <div class="h-meta">{{ h.created_at?.slice(0,16) }} · {{ h.explanation_level }}</div>
            </div>
          </div>
          <el-empty v-if="history.length === 0" description="暂无问答记录" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import { askQuestionStream, getQAHistory } from '../api/qa'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'

const messages = ref([])
const inputText = ref('')
const sending = ref(false)
const questionType = ref('text')
const explanationLevel = ref('standard')
const history = ref([])
const chatBox = ref(null)
const abortStream = ref(null)

const quickQuestions = [
  'AI智能体和大模型有什么区别？',
  '什么是思维链(Chain-of-Thought)提示？',
  'Agent的工具调用(Tool Use)是如何工作的？',
  '多智能体系统如何解决冲突？',
  'LangChain框架的核心组件有哪些？'
]

onMounted(async () => {
  try { history.value = (await getQAHistory()).items || [] } catch(e) {}
})

function renderMarkdown(text) {
  if (!text) return ''
  return marked(text, { breaks: true })
}

async function sendMessage() {
  if (!inputText.value.trim() || sending.value) return
  const q = inputText.value.trim()

  // 添加用户消息
  messages.value.push({ role: 'user', content: q })
  inputText.value = ''
  sending.value = true

  // 添加空的助手消息占位，流式填充内容
  messages.value.push({ role: 'assistant', content: '' })
  const assistantIdx = messages.value.length - 1

  const scrollToBottom = () => {
    nextTick(() => {
      if (chatBox.value) chatBox.value.scrollTop = chatBox.value.scrollHeight
    })
  }
  scrollToBottom()

  abortStream.value = askQuestionStream(
    {
      question: q,
      question_type: questionType.value,
      explanation_level: explanationLevel.value
    },
    {
      onChunk(chunkText, fullAnswer) {
        // 通过数组索引触发 Vue 响应式更新
        messages.value[assistantIdx] = { role: 'assistant', content: fullAnswer }
        scrollToBottom()
      },
      onDone(fullAnswer) {
        messages.value[assistantIdx] = { role: 'assistant', content: fullAnswer }
        sending.value = false
        abortStream.value = null
        scrollToBottom()
        // 刷新历史记录
        getQAHistory().then(res => { history.value = (res && res.items) || [] }).catch(() => {})
      },
      onError(err) {
        messages.value[assistantIdx] = { role: 'assistant', content: `❌ **出错了**: ${err.message}` }
        sending.value = false
        abortStream.value = null
        ElMessage.error(err.message || '流式请求失败')
      }
    }
  )
}

function stopStreaming() {
  if (abortStream.value) {
    abortStream.value()
    abortStream.value = null
    sending.value = false
  }
}

function quickAsk(q) {
  inputText.value = q
  sendMessage()
}

function loadHistory(h) {
  messages.value = [
    { role: 'user', content: h.question },
    { role: 'assistant', content: h.answer }
  ]
  nextTick(() => { if (chatBox.value) chatBox.value.scrollTop = chatBox.value.scrollHeight })
}
</script>

<style scoped>
.page-title { display: flex; align-items: center; gap: 8px; font-size: 16px; font-weight: bold; }
.chat-card { height: 100%; display: flex; flex-direction: column; }
.chat-messages { flex: 1; overflow-y: auto; padding: 8px 0; }
.welcome-msg { text-align: center; padding: 40px 20px; }
.welcome-msg h3 { margin: 12px 0 8px; color: #303133; }
.welcome-msg p { color: #909399; font-size: 14px; margin-bottom: 16px; }
.quick-tag { cursor: pointer; margin: 4px; }
.quick-tag:hover { background: #409EFF; color: #fff; }
.message { display: flex; gap: 10px; padding: 12px 0; border-bottom: 1px solid #f5f5f5; }
.message.user { flex-direction: row-reverse; }
.message.assistant .msg-content { background: #e6f7ff; border-radius: 0 12px 12px 12px; }
.message.user .msg-content { background: #f0f0f0; border-radius: 12px 0 12px 12px; }
.msg-content { padding: 12px 16px; max-width: 80%; line-height: 1.7; font-size: 14px; }
.msg-content :deep(p) { margin: 4px 0; }
.msg-content :deep(pre) { background: #282c34; color: #abb2bf; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 13px; }
.msg-content :deep(code) { background: #f5f5f5; padding: 2px 6px; border-radius: 4px; font-size: 13px; }
.msg-content :deep(pre code) { background: none; padding: 0; }
.chat-input { margin-top: 12px; }
.input-options { margin-bottom: 8px; }
.text-input { margin: 8px 0; }
.history-item { padding: 10px; border-bottom: 1px solid #f5f5f5; cursor: pointer; }
.history-item:hover { background: #f5f7fa; }
.h-question { font-size: 13px; color: #303133; }
.h-meta { font-size: 12px; color: #c0c4cc; margin-top: 4px; }
</style>
