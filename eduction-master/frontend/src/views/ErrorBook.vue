<template>
  <div class="error-book-page">
    <!-- 第一级：测评会话列表 -->
    <el-card v-if="activeSession === undefined" shadow="hover" v-loading="loading">
      <template #header>
        <div style="display:flex;justify-content:space-between;align-items:center">
          <div class="page-title"><el-icon><EditPen /></el-icon> 错题本</div>
          <el-tag type="danger">共 {{ totalErrors }} 道错题 · {{ sessions.length }} 次测评</el-tag>
        </div>
      </template>

      <el-empty v-if="sessions.length === 0 && !loading" description="暂无错题，继续保持！">
        <el-button type="primary" @click="$router.push('/diagnosis')">去做测评</el-button>
      </el-empty>

      <div v-for="s in sessions" :key="s.session_id ?? 'orphan'" class="session-card" @click="openSession(s)">
        <div class="session-left">
          <div class="session-label">{{ s.label }}</div>
          <div class="session-meta">
            <span v-if="s.quiz_time">{{ s.quiz_time }}</span>
            <span v-if="s.stage && s.stage !== '未知'"> · {{ s.stage }}</span>
            <span v-if="s.total > 0"> · {{ s.score }}/{{ s.total }} 分</span>
          </div>
        </div>
        <div class="session-right">
          <el-tag type="danger" size="large">{{ s.error_count }} 道错题</el-tag>
          <el-button type="danger" size="small" plain @click.stop="handleDeleteSession(s)" :loading="deleting === deleteKey(s)">
            <el-icon><Delete /></el-icon>
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- 第二级：某次测评的错题详情 -->
    <el-card v-else shadow="hover" v-loading="loadingDetail">
      <template #header>
        <div style="display:flex;justify-content:space-between;align-items:center">
          <div style="display:flex;align-items:center;gap:12px">
            <el-button @click="backToSessions" text><el-icon><ArrowLeft /></el-icon> 返回</el-button>
            <span class="page-title">{{ currentSession?.label }}</span>
            <el-tag type="danger">{{ sessionErrors.total }} 道错题</el-tag>
          </div>
          <el-button type="danger" plain @click="handleDeleteSession(currentSession)" :loading="deleting === deleteKey(currentSession)">
            <el-icon><Delete /></el-icon> 删除本组全部错题
          </el-button>
        </div>
      </template>

      <el-empty v-if="!sessionErrors.items?.length && !loadingDetail" description="该测评没有错题" />

      <div v-for="error in sessionErrors.items" :key="error.id" class="error-card">
        <div class="error-header">
          <div>
            <el-tag :type="getErrorTypeColor(error.error_type)" size="small">{{ error.error_type }}</el-tag>
            <el-tag type="info" size="small" style="margin-left:8px">{{ error.knowledge_tag }}</el-tag>
            <span style="margin-left:8px;font-size:12px;color:#c0c4cc">{{ error.created_at?.slice(0,16) }}</span>
          </div>
          <el-tag v-if="error.reviewed" type="success" size="small">已复习</el-tag>
          <el-button v-else type="success" size="small" @click="handleReview(error.id)">标记已复习</el-button>
        </div>
        <div class="error-question">
          <strong>题目：</strong>{{ getQuestionText(error) }}
        </div>
        <div class="error-answer">
          <div><span class="wrong">✗ 你的答案：{{ error.user_answer || '未作答' }}</span></div>
          <div><span class="correct">✓ 正确答案：{{ error.correct_answer }}</span></div>
        </div>
        <div class="error-analysis">
          <strong>解析：</strong>{{ getAnalysisText(error) }}
        </div>
      </div>

      <!-- 分页 -->
      <div v-if="sessionErrors.total_pages > 1" style="text-align:center;margin-top:16px">
        <el-pagination
          v-model:current-page="detailPage"
          :page-size="sessionErrors.page_size || 50"
          :total="sessionErrors.total"
          layout="prev, pager, next, total"
          @current-change="handleDetailPageChange"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useLearningStore } from '../stores/learning'
import { reviewError } from '../api/learning'
import { ElMessage, ElMessageBox } from 'element-plus'

const store = useLearningStore()
const loading = ref(false)
const loadingDetail = ref(false)
const activeSession = ref(undefined)  // null=展示列表, session_id=展示某次测评
const detailPage = ref(1)
const deleting = ref(null)

function deleteKey(s) {
  return s?.session_id ?? '__orphan__'
}

onMounted(async () => {
  await loadSessions()
})

const sessions = computed(() => store.errorSessions)
const sessionErrors = computed(() => store.sessionErrors)
const currentSession = computed(() => store.errorSessions.find(s => s.session_id === activeSession.value))

const totalErrors = computed(() => store.errorSessions.reduce((sum, s) => sum + s.error_count, 0))

async function loadSessions() {
  loading.value = true
  try {
    await store.fetchErrorSessions()
  } catch(e) {
    console.error('加载错题分组失败:', e)
  } finally {
    loading.value = false
  }
}

async function openSession(session) {
  activeSession.value = session.session_id
  detailPage.value = 1
  await loadSessionErrors()
}

async function loadSessionErrors() {
  loadingDetail.value = true
  try {
    await store.fetchSessionErrors(activeSession.value, detailPage.value)
  } catch(e) {
    console.error('加载错题详情失败:', e)
  } finally {
    loadingDetail.value = false
  }
}

async function backToSessions() {
  activeSession.value = undefined
  detailPage.value = 1
  await loadSessions()
}

async function handleDeleteSession(session) {
  const sid = session.session_id
  const key = deleteKey(session)
  try {
    await ElMessageBox.confirm(
      `确认删除「${session.label}」的全部 ${session.error_count} 道错题？此操作不可恢复。`,
      '删除错题组',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch { return }

  deleting.value = key
  try {
    await store.removeSession(sid)
    ElMessage.success(`已删除 ${session.error_count} 道错题`)
    if (activeSession.value !== undefined) {
      activeSession.value = undefined
      detailPage.value = 1
    }
    await loadSessions()
  } catch(e) {
    ElMessage.error('删除失败')
  } finally {
    deleting.value = null
  }
}

async function handleDetailPageChange(page) {
  detailPage.value = page
  await loadSessionErrors()
}

async function handleReview(id) {
  try {
    await reviewError(id)
    ElMessage.success('已标记为已复习')
    await loadSessionErrors()
  } catch(e) { ElMessage.error('操作失败') }
}

function getQuestionText(error) {
  if (error.question_data?.question) return error.question_data.question
  if (typeof error.question_data === 'string') {
    try {
      const parsed = JSON.parse(error.question_data)
      return parsed.question || '查看详情'
    } catch {
      return error.question_data.slice(0, 100) || '查看详情'
    }
  }
  return '查看详情'
}

function getAnalysisText(error) {
  if (error.question_data?.analysis) return error.question_data.analysis
  if (typeof error.question_data === 'string') {
    try {
      const parsed = JSON.parse(error.question_data)
      return parsed.analysis || '暂无解析'
    } catch {
      return '暂无解析'
    }
  }
  return '暂无解析'
}

function getErrorTypeColor(type) {
  const map = {
    '概念认知偏差': 'warning',
    '代码语法失误': 'danger',
    '知识点遗漏': 'info',
    '审题理解偏差': ''
  }
  return map[type] || ''
}
</script>

<style scoped>
.page-title { display: flex; align-items: center; gap: 8px; font-size: 16px; font-weight: bold; }

.session-card {
  display: flex; justify-content: space-between; align-items: center;
  padding: 16px 20px; margin-bottom: 8px;
  background: #fafafa; border-radius: 10px; border: 1px solid #f0f0f0;
  cursor: pointer; transition: all .2s;
}
.session-card:hover { background: #f0f5ff; border-color: #a0c4ff; }
.session-left { flex: 1; }
.session-label { font-size: 15px; font-weight: 500; color: #303133; margin-bottom: 4px; }
.session-meta { font-size: 12px; color: #909399; }
.session-right { display: flex; align-items: center; gap: 12px; }

.error-card { padding: 20px; margin-bottom: 12px; background: #fafafa; border-radius: 12px; border: 1px solid #f0f0f0; }
.error-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.error-question { font-size: 14px; color: #303133; margin-bottom: 8px; line-height: 1.5; }
.error-answer { margin-bottom: 8px; font-size: 14px; }
.wrong { color: #F56C6C; }
.correct { color: #67C23A; }
.error-analysis { font-size: 13px; color: #606266; background: #fff; padding: 10px; border-radius: 8px; border-left: 3px solid #409EFF; }
</style>
