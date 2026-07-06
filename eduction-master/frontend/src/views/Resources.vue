<template>
  <div class="resources-page">
    <el-tabs v-model="activeTab">
      <el-tab-pane label="个性化推荐" name="recommend">
        <el-row :gutter="20">
          <el-col :span="8" v-for="item in recommendations" :key="item.resource.id">
            <el-card shadow="hover" class="resource-card" @click="openResource(item.resource)">
              <template #header>
                <div style="display:flex;justify-content:space-between;align-items:center">
                  <el-tag :type="getDiffType(item.resource.difficulty)" size="small">{{ item.resource.difficulty }}</el-tag>
                  <div>
                    <el-button v-if="item.resource.url" text size="small" @click.stop="openResource(item.resource)" type="primary">
                      <el-icon><Link /></el-icon> 阅读
                    </el-button>
                    <el-button text @click.stop="toggleCollect(item.resource.id)" :type="isCollected(item.resource.id) ? 'warning' : ''">
                      <el-icon><StarFilled v-if="isCollected(item.resource.id)" /><Star v-else /></el-icon>
                    </el-button>
                  </div>
                </div>
              </template>
              <h4>{{ item.resource.title }}</h4>
              <p class="res-summary">{{ item.resource.summary }}</p>
              <div class="res-meta">
                <el-tag v-for="t in item.resource.tags?.slice(0,3)" :key="t" size="small" type="info" style="margin:2px">{{ t }}</el-tag>
              </div>
              <div class="res-footer">
                <span><el-icon><Timer /></el-icon> {{ item.resource.duration }}</span>
                <el-tag type="warning" size="small">{{ item.reason }}</el-tag>
              </div>
            </el-card>
          </el-col>
        </el-row>
        <el-empty v-if="!recommendations.length" description="完成测评后可获取个性化推荐" />
      </el-tab-pane>
      <el-tab-pane label="全部资源" name="all">
        <div class="filter-bar">
          <el-select v-model="filterCategory" placeholder="分类筛选" clearable style="width:200px" @change="fetchAll">
            <el-option v-for="c in categories" :key="c" :label="c" :value="c" />
          </el-select>
          <el-select v-model="filterDifficulty" placeholder="难度筛选" clearable style="width:150px;margin-left:12px" @change="fetchAll">
            <el-option label="Lv1入门" value="Lv1入门" /><el-option label="Lv2中等" value="Lv2中等" /><el-option label="Lv3高阶" value="Lv3高阶" />
          </el-select>
        </div>
        <el-row :gutter="20" style="margin-top:16px">
          <el-col :span="6" v-for="item in allResources.items" :key="item.id">
            <el-card shadow="hover" class="resource-card-small" @click="openResource(item)">
              <div style="display:flex;justify-content:space-between;align-items:flex-start">
                <el-tag :type="getDiffType(item.difficulty)" size="small">{{ item.difficulty }}</el-tag>
                <el-button v-if="item.url" text size="small" type="primary" @click.stop="openResource(item)">
                  <el-icon><Link /></el-icon>
                </el-button>
              </div>
              <h4 style="margin:8px 0">{{ item.title }}</h4>
              <p class="res-summary">{{ item.summary?.slice(0,60) }}...</p>
              <span style="font-size:12px;color:#c0c4cc">{{ item.duration }} · {{ item.category }}</span>
            </el-card>
          </el-col>
        </el-row>
        <el-pagination v-if="allResources.total > allResources.page_size" :total="allResources.total" :page-size="allResources.page_size" :current-page="currentPage" @current-change="fetchAll" layout="prev, pager, next" style="margin-top:20px;text-align:center" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getRecommendations, getResourceList, collectResource, getCollectedResources } from '../api/resource'
import { ElMessage } from 'element-plus'

const activeTab = ref('recommend')
const recommendations = ref([])
const allResources = ref({ items: [], total: 0 })
const collected = ref([])
const categories = ref([])
const filterCategory = ref('')
const filterDifficulty = ref('')
const currentPage = ref(1)

onMounted(async () => {
  try { recommendations.value = await getRecommendations() } catch(e) {}
  try {
    allResources.value = await getResourceList({ page: 1 })
    categories.value = allResources.value.categories || []
  } catch(e) {}
  try { collected.value = await getCollectedResources() } catch(e) {}
})

async function fetchAll(page = 1) {
  currentPage.value = page
  allResources.value = await getResourceList({ page, category: filterCategory.value, difficulty: filterDifficulty.value })
}

function getDiffType(d) { return d === 'Lv1入门' ? 'success' : d === 'Lv2中等' ? 'warning' : 'danger' }

function isCollected(id) { return collected.value.some(c => c.id === id) }

function openResource(resource) {
  if (resource.url) {
    window.open(resource.url, '_blank')
  } else {
    ElMessage.info('该资源暂无外部链接')
  }
}

async function toggleCollect(id) {
  try {
    await collectResource(id)
    collected.value = await getCollectedResources()
  } catch(e) {}
}
</script>

<style scoped>
.resource-card { height: 100%; cursor: pointer; }
.resource-card:hover { transform: translateY(-4px); transition: 0.3s; }
.resource-card h4 { margin: 8px 0; font-size: 14px; }
.res-summary { color: #909399; font-size: 13px; line-height: 1.5; }
.res-meta { margin: 8px 0; }
.res-footer { display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: #c0c4cc; margin-top: 8px; }
.resource-card-small { cursor: pointer; margin-bottom: 16px; }
.resource-card-small:hover { box-shadow: 0 4px 12px rgba(0,0,0,0.1); }
.filter-bar { margin-bottom: 8px; }
</style>
