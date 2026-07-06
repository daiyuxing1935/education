<template>
  <div class="companion-page">
    <el-row :gutter="20">
      <el-col :span="16">
        <el-card shadow="hover" style="margin-bottom:20px">
          <template #header><div class="page-title"><el-icon><Sunny /></el-icon> 今日学习任务 {{ today }}</div></template>
          <div v-if="tasks?.tasks">
            <div v-for="(task, idx) in tasks.tasks" :key="idx" class="daily-task">
              <div class="task-check">
                <el-checkbox :model-value="task.done" size="large" @change="handleTaskToggle(idx)" />
                <div>
                  <div class="task-topic">{{ task.topic }}</div>
                  <div class="task-info">知识点: {{ task.knowledge }} | 行动: {{ task.action }}</div>
                  <div class="task-info">资源: {{ task.resource }} | 验收: {{ task.check }}</div>
                </div>
              </div>
            </div>
            <el-alert v-if="tasks.study_tips" :title="tasks.study_tips" type="success" :closable="false" style="margin-top:16px" />
            <div style="text-align:center;margin-top:16px">
              <el-button type="primary" @click="handleCompleteAll">完成今日所有任务</el-button>
            </div>
          </div>
          <el-empty v-else description="暂无每日任务"><el-button type="primary" @click="goToPath">去生成学习路径</el-button></el-empty>
        </el-card>

        <el-card shadow="hover">
          <template #header><div class="page-title"><el-icon><Bell /></el-icon> 学习提醒</div></template>
          <el-timeline>
            <el-timeline-item timestamp="每日 09:00" type="primary">📖 晨间学习提醒 - 复习昨日知识点</el-timeline-item>
            <el-timeline-item timestamp="每日 14:00" type="warning">✏️ 午后练习提醒 - 完成每日习题</el-timeline-item>
            <el-timeline-item timestamp="每日 20:00" type="success">📊 晚间复盘提醒 - 总结今日学习成果</el-timeline-item>
            <el-timeline-item timestamp="每周日" type="danger">📋 周报生成提醒 - 查看本周学习报告</el-timeline-item>
          </el-timeline>
          <div style="margin-top:12px">
            <el-switch v-model="reminderOn" active-text="开启学习提醒" inactive-text="关闭提醒" />
            <el-text type="info" size="small" style="margin-left:8px">开启后将在设定时间推送学习提醒</el-text>
          </div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="hover" style="margin-bottom:20px">
          <template #header>学习策略优化</template>
          <el-alert title="AI学习策略分析" type="info" :closable="false" description="基于你的学习数据，AI建议：" style="margin-bottom:12px" />
          <div v-if="strategies.length">
            <div v-for="(s, i) in strategies" :key="i" class="strategy-item">
              <el-icon :color="s.color"><component :is="s.icon" /></el-icon> {{ s.text }}
            </div>
          </div>
          <div v-else class="strategy-item" style="color:#909399">
            完成更多测评以获取个性化学习策略建议
          </div>
        </el-card>
        <el-card shadow="hover">
          <template #header>学伴陪伴模式</template>
          <div class="companion-mode">
            <el-icon :size="40" color="#409EFF"><Cpu /></el-icon>
            <p>沉浸式学习陪伴已就绪</p>
            <el-tag type="success">AI学伴在线</el-tag>
            <div style="margin-top:12px;text-align:left">
              <p style="font-size:13px;color:#606266">💡 学习中遇到疑问？随时切换到答疑页面提问</p>
              <p style="font-size:13px;color:#606266">📝 学完一个知识点？让AI帮你抽查巩固</p>
              <p style="font-size:13px;color:#606266">🔄 容易遗忘？AI会定时提醒你复习</p>
            </div>
            <el-button type="primary" style="margin-top:12px" @click="$router.push('/qa')">立即提问</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useLearningStore } from '../stores/learning'
import { getStats } from '../api/analytics'
import { ElMessage } from 'element-plus'

const router = useRouter()
const store = useLearningStore()
const tasks = ref(null)
const reminderOn = ref(true)
const today = new Date().toLocaleDateString('zh-CN')
const strategies = ref([])

function enrichTasks(data) {
  if (!data) return data
  const completed = data.completed
  if (data.tasks) {
    data.tasks = data.tasks.map(t => ({ ...t, done: completed }))
  }
  return data
}

onMounted(async () => {
  try {
    tasks.value = enrichTasks(await store.fetchTasks())
  } catch(e) {}
  try {
    const stats = await getStats()
    generateStrategies(stats)
  } catch(e) {}
})

function generateStrategies(stats) {
  const items = []
  const correctRate = parseFloat(stats.avg_correct_rate) || 0
  const totalQuestions = stats.total_questions || 0
  const studyDays = stats.study_days || stats.total_study_duration || 0
  const errorCount = stats.error_count || 0

  if (errorCount > 3) {
    items.push({ icon: 'Warning', color: '#E6A23C', text: `错题数${errorCount}道，建议错题重做而非仅看解析` })
  }
  if (correctRate < 60 && totalQuestions > 5) {
    items.push({ icon: 'DataAnalysis', color: '#409EFF', text: `正确率${correctRate}%，建议采用间隔重复法巩固基础` })
  }
  if (studyDays < 3 && totalQuestions > 0) {
    items.push({ icon: 'Timer', color: '#67C23A', text: `累计学习${studyDays}天，建议保持每周至少学习5天` })
  }
  if (correctRate >= 80 && totalQuestions > 10) {
    items.push({ icon: 'Star', color: '#409EFF', text: '正确率优秀，可适当加速理论模块，挑战高阶内容' })
  }
  if (totalQuestions === 0) {
    items.push({ icon: 'EditPen', color: '#409EFF', text: '还没有做题记录，建议先完成一次学情诊断测评' })
  }
  if (!items.length) {
    items.push({ icon: 'Star', color: '#67C23A', text: '学习状态良好，继续保持当前节奏！' })
  }
  strategies.value = items
}

async function handleTaskToggle(idx) {
  try {
    const isCompleted = tasks.value?.completed
    await store.finishTask('', isCompleted ? 0 : 1)
    tasks.value = enrichTasks(await store.fetchTasks())
    ElMessage.success(isCompleted ? '任务已重新打开' : '任务已完成！')
  } catch(e) { ElMessage.error('操作失败') }
}

async function handleCompleteAll() {
  try {
    await store.finishTask()
    tasks.value = enrichTasks(await store.fetchTasks())
    ElMessage.success('今日任务全部完成！继续保持！')
  } catch(e) { ElMessage.error('操作失败') }
}

function goToPath() { router.push('/learning-path') }
</script>

<style scoped>
.page-title { display: flex; align-items: center; gap: 8px; font-size: 16px; font-weight: bold; }
.daily-task { padding: 16px; border-bottom: 1px solid #f0f0f0; }
.task-check { display: flex; align-items: flex-start; gap: 12px; }
.task-topic { font-size: 15px; font-weight: 500; color: #303133; margin-bottom: 4px; }
.task-info { font-size: 13px; color: #909399; }
.strategy-item { padding: 8px 0; font-size: 13px; color: #606266; display: flex; align-items: center; gap: 8px; border-bottom: 1px solid #f5f5f5; }
.companion-mode { text-align: center; padding: 16px 0; }
.companion-mode p { margin: 8px 0; color: #606266; }
</style>
