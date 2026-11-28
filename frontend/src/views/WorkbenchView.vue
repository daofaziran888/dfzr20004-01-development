<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :disabled="actionDisabled(action, row)"
              :title="actionDisabledReason(action, row)"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="reroutePanels[meta.key]"
              class="link inspect"
              type="button"
              :data-testid="`inspect-${row.id}`"
              @click="inspectReroute(row)"
            >
              {{ reroutePanelTitle }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="reroutePanels[meta.key]" class="reroute-panel" data-testid="reroute-panel">
      <header class="reroute-panel-head">
        <h3>{{ reroutePanelTitle }}</h3>
        <span class="page-desc">{{ reroutePanelDesc }}</span>
      </header>

      <label class="filter-item reroute-picker">
        <span>{{ reroutePickerLabel }}</span>
        <select v-model="rerouteTargetId" data-testid="reroute-target" @change="loadReroutePanel">
          <option :value="''">请选择</option>
          <option v-for="row in rows" :key="String(row.id)" :value="String(row.id)">
            {{ rerouteOptionLabel(row) }}
          </option>
        </select>
      </label>

      <p v-if="rerouteError" class="error-text">{{ rerouteError }}</p>

      <!-- 航线：改航候选视图 -->
      <template v-if="reroutePanels[meta.key] === 'candidates' && candidates">
        <p class="reroute-line-state">
          原航线 <strong>{{ candidates.原航线 }}</strong> 当前
          <span :class="candidates.原线可通行 ? 'tag-ok' : 'tag-bad'">{{ candidates.通航状态 }}</span>，
          备用线剩余 <strong data-testid="free-positions">{{ candidates.free_position_count }}</strong> 个改航位置。
        </p>

        <table class="data-table" data-testid="candidate-table">
          <thead>
            <tr>
              <th>候选航线</th>
              <th>可办时段</th>
              <th>可确认出发时刻</th>
              <th>剩余位置</th>
              <th>位置占用</th>
              <th>已发回执</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in candidates.candidates" :key="`${item.备用航线}-${item.可办时段}`">
              <td>{{ item.备用航线 }}</td>
              <td>{{ item.可办时段 }}</td>
              <td>{{ item.可确认出发时刻 }}</td>
              <td :data-testid="`candidate-free-${item.备用航线}`">
                <span :class="item.剩余位置 > 0 ? 'tag-ok' : 'tag-bad'">{{ item.剩余位置 }}</span>
              </td>
              <td>
                <span v-for="position in item.positions" :key="position.id" class="position-chip">
                  {{ position.位置编号 }} ·
                  {{ position.free ? '可预约' : position.status }}
                  <template v-if="position.held_by">（{{ position.held_by }}）</template>
                </span>
                <span v-if="!item.positions.length">未开放位置</span>
              </td>
              <td>
                <span v-for="receipt in item.receipts" :key="receipt.回执编号" class="receipt-chip">
                  {{ receipt.回执编号 }} · {{ receipt.船舶 }}
                </span>
                <span v-if="!item.receipts.length">—</span>
              </td>
            </tr>
            <tr v-if="!candidates.candidates.length">
              <td colspan="6" class="empty-state">该航线暂未开放改航位置</td>
            </tr>
          </tbody>
        </table>

        <div class="reroute-split">
          <section>
            <h4>已发出的改航预约回执</h4>
            <table class="data-table" data-testid="issued-receipt-table">
              <thead>
                <tr><th>回执编号</th><th>船舶</th><th>备用航线</th><th>原排期</th><th>确认出发时刻</th><th>状态</th></tr>
              </thead>
              <tbody>
                <tr v-for="receipt in candidates.issued_receipts" :key="receipt.回执编号">
                  <td>{{ receipt.回执编号 }}</td>
                  <td>{{ receipt.船舶 }}</td>
                  <td>{{ receipt.备用航线 }}</td>
                  <td>{{ receipt.原排期 }}</td>
                  <td>{{ receipt.确认出发时刻 }}</td>
                  <td>{{ receipt.status }}</td>
                </tr>
                <tr v-if="!candidates.issued_receipts.length">
                  <td colspan="6" class="empty-state">还没有发出的改航回执</td>
                </tr>
              </tbody>
            </table>
          </section>
          <section>
            <h4>等候中的船与受阻原因</h4>
            <table class="data-table" data-testid="waiting-table">
              <thead>
                <tr><th>申请编号</th><th>船舶</th><th>原排期</th><th>状态</th><th>为什么还走不了备用线</th></tr>
              </thead>
              <tbody>
                <tr v-for="ship in candidates.waiting_ships" :key="ship.id">
                  <td>{{ ship.申请编号 }}</td>
                  <td>{{ ship.船舶 }}</td>
                  <td>{{ ship.原排期 }}</td>
                  <td>{{ ship.状态 }}</td>
                  <td>{{ ship.等候原因 }}</td>
                </tr>
                <tr v-if="!candidates.waiting_ships.length">
                  <td colspan="5" class="empty-state">当前没有等候中的船</td>
                </tr>
              </tbody>
            </table>
          </section>
        </div>
      </template>

      <!-- 航次：排定结果 + 关联回执 -->
      <template v-if="reroutePanels[meta.key] === 'state' && rerouteState">
        <p class="reroute-line-state" data-testid="voyage-reroute-message">
          {{ rerouteState.message }}
        </p>
        <dl class="reroute-facts">
          <div><dt>原航线</dt><dd>{{ rerouteState.original_route }}（{{ rerouteState.navigation_status }}）</dd></div>
          <div><dt>原排期</dt><dd>{{ rerouteState.original_departure || '—' }}</dd></div>
          <div><dt>可确认出发时刻</dt><dd data-testid="confirmed-departure">{{ rerouteState.confirmed_departure }}</dd></div>
          <div><dt>采用航线</dt><dd>{{ rerouteState.planned_line }}</dd></div>
          <div v-if="rerouteState.receipt">
            <dt>关联回执</dt>
            <dd>{{ rerouteState.receipt.回执编号 }}（{{ rerouteState.receipt.status }}）· {{ rerouteState.receipt.备用航线 }}</dd>
          </div>
          <div v-if="rerouteState.blocked_reason"><dt>受阻原因</dt><dd class="tag-bad">{{ rerouteState.blocked_reason }}</dd></div>
        </dl>
        <table v-if="rerouteState.waiting_requests?.length" class="data-table" data-testid="voyage-waiting-table">
          <thead>
            <tr><th>申请编号</th><th>船舶</th><th>状态</th><th>等候原因</th></tr>
          </thead>
          <tbody>
            <tr v-for="request in rerouteState.waiting_requests ?? []" :key="request.id">
              <td>{{ request.申请编号 }}</td>
              <td>{{ request.船舶 }}</td>
              <td>{{ request.状态 }}</td>
              <td>{{ request.等候原因 }}</td>
            </tr>
          </tbody>
        </table>
      </template>

      <!-- 改航申请：当前位置与回执 -->
      <template v-if="reroutePanels[meta.key] === 'receipt' && requestReceipt">
        <dl class="reroute-facts" data-testid="request-receipt">
          <div><dt>回执编号</dt><dd>{{ requestReceipt.回执编号 }}</dd></div>
          <div><dt>签发状态</dt><dd>{{ requestReceipt.status }}</dd></div>
          <div><dt>船舶</dt><dd>{{ requestReceipt.船舶 }}</dd></div>
          <div><dt>原排期</dt><dd>{{ requestReceipt.原排期 }}</dd></div>
          <div><dt>原航线</dt><dd>{{ requestReceipt.原航线 }}</dd></div>
          <div><dt>备用航线</dt><dd>{{ requestReceipt.备用航线 }}</dd></div>
          <div><dt>可办时段</dt><dd>{{ requestReceipt.可办时段 }}</dd></div>
          <div><dt>确认出发时刻</dt><dd>{{ requestReceipt.确认出发时刻 }}</dd></div>
        </dl>
        <p v-if="requestReceipt.status === '已作废'" class="tag-bad">
          该回执已作废，原排期 {{ requestReceipt.原排期 }} 仍可查询。
        </p>
      </template>
      <p v-else-if="reroutePanels[meta.key] === 'receipt' && rerouteTargetId" class="empty-state">
        该申请还没有签发回执
      </p>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="isRequiredField(field)"
          />
        </label>
        <!-- 跨模块引用字段输入 -->
        <label v-for="ref in refFields" :key="ref" class="create-field">
          <span>{{ ref }}</span>
          <input v-model="createValues[ref]" :data-testid="`create-${ref}`" :placeholder="`关联${ref}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import { fetchJson } from '@/api/client'
import type { RerouteCandidates, RerouteState } from '@/data/reroute'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

// 跨模块引用字段（从模块配置读取）
const refFieldMap: Record<string, string[]> = {
  vessel: [],
  crew: ['vessel_id'],
  route: [],
  voyage: ['vessel_id', 'route_id'],
  lock_booking: ['voyage_id'],
  cargo_manifest: ['voyage_id'],
  load_plan: ['voyage_id', 'cargo_manifest_id'],
  fuel_supply: ['vessel_id', 'voyage_id'],
  port_berth: ['vessel_id', 'voyage_id'],
  water_gauge: ['route_id'],
  weather_alert: ['route_id'],
  cargo_damage: ['voyage_id', 'cargo_manifest_id'],
  maintenance: ['vessel_id'],
  toll_fee: ['voyage_id', 'vessel_id'],
  ais_track: ['voyage_id', 'vessel_id'],
  incident_log: ['voyage_id', 'route_id'],
  discharge: ['voyage_id', 'cargo_manifest_id'],
  season_ban: ['route_id'],
  reroute_position: ['route_id', 'original_route_id'],
  reroute_request: ['voyage_id', 'position_id', 'original_route_id'],
  reroute_receipt: ['request_id', 'position_id', 'voyage_id'],
}
const refFields = computed(() => refFieldMap[meta.key] ?? [])

// Pipeline 面板：航次/船舶/货损/航线/运单的全程链路
const pipelineLabels: Record<string, { label: string; path: string }> = {
  voyage: { label: '航次全程跟踪', path: '/api/pipeline/voyage/' },
  vessel: { label: '船舶运营全景', path: '/api/pipeline/vessel/' },
  cargo_damage: { label: '货损追溯链', path: '/api/pipeline/damage/' },
  route: { label: '航线安全状态', path: '/api/pipeline/route/' },
  cargo_manifest: { label: '运单装卸核验', path: '/api/pipeline/manifest/' },
}
const pipelineData = ref<Record<string, unknown> | null>(null)
const showPipeline = ref(false)

// 改航联动面板：航线看候选视图，航次看排定结果，申请看回执
const reroutePanels: Record<string, string> = {
  route: 'candidates',
  voyage: 'state',
  reroute_request: 'receipt',
}
const rerouteTargetId = ref('')
const candidates = ref<RerouteCandidates | null>(null)
const rerouteState = ref<RerouteState | null>(null)
const requestReceipt = ref<Record<string, string | number | null> | null>(null)
const rerouteError = ref('')

const reroutePanelTitle = computed(() => {
  if (meta.key === 'route') return '改航候选视图'
  if (meta.key === 'voyage') return '排定航次结果'
  return '改航预约回执'
})
const reroutePickerLabel = computed(() => {
  if (meta.key === 'route') return '选择要改航的航线'
  if (meta.key === 'voyage') return '选择待发航次'
  return '选择改航申请'
})
const reroutePanelDesc = computed(() => {
  if (meta.key === 'route') return '候选航线、可办时段、已发回执与等候中的船；同一位置只有一张有效回执。'
  if (meta.key === 'voyage') return '读取关联回执，写清可确认的出发时刻和仍在等候的船。'
  return '申请签发的回执；作废后仍保留原排期供追溯。'
})

function rerouteOptionLabel(row: EntryRow): string {
  if (meta.key === 'route') {
    return `${row.起点港}→${row.终点港}（${row.通航状态 || row.status}）`
  }
  if (meta.key === 'reroute_request') {
    return `${row.申请编号} · ${row.船舶}（${row.status}）`
  }
  if (meta.key === 'voyage') {
    return `${row.航次编号} · 计划开航 ${row.计划开航}（${row.status}）`
  }
  return String(row.id)
}

async function loadReroutePanel() {
  rerouteError.value = ''
  const target = rerouteTargetId.value
  if (!target) {
    candidates.value = null
    rerouteState.value = null
    requestReceipt.value = null
    return
  }
  try {
    if (meta.key === 'route') {
      candidates.value = await fetchJson<RerouteCandidates>(
        `/api/pipeline/route/${target}/reroute-candidates`,
      )
    } else if (meta.key === 'voyage') {
      rerouteState.value = await fetchJson<RerouteState>(
        `/api/pipeline/voyage/${target}/reroute-state`,
      )
    } else if (meta.key === 'reroute_request') {
      try {
        requestReceipt.value = await fetchJson<Record<string, string | number | null>>(
          `/api/reroute_request/${target}/receipt`,
        )
      } catch {
        // 申请还没签发回执，属于正常状态，不弹错误
        requestReceipt.value = null
      }
    }
  } catch (error) {
    rerouteError.value = error instanceof Error ? error.message : '改航数据读取失败'
  }
}

function inspectReroute(row: EntryRow) {
  rerouteTargetId.value = String(row.id)
  void loadReroutePanel()
}
async function loadPipeline(row: EntryRow) {
  const info = pipelineLabels[meta.key]
  if (!info) return
  try {
    pipelineData.value = await fetchJson(`${info.path}${row.id}/full-track`)
    showPipeline.value = true
  } catch {
    pipelineData.value = null
  }
}

function isRequiredField(field: string): boolean {
  return meta.requiredFields ? meta.requiredFields.includes(field) : true
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

function actionDisabled(action: string, row: EntryRow): boolean {
  if (meta.key === 'reroute_request' && action === '出示回执') {
    return !row.receipt_id
  }
  if (meta.key === 'reroute_receipt' && action === '撤销回执') {
    return row.status !== '有效'
  }
  return false
}

function actionDisabledReason(action: string, row: EntryRow): string {
  if (meta.key === 'reroute_request' && action === '出示回执' && !row.receipt_id) {
    return '该申请还没有有效回执'
  }
  if (meta.key === 'reroute_receipt' && action === '撤销回执' && row.status !== '有效') {
    return '只有有效回执可以撤销'
  }
  return ''
}

// 覆盖原 runAction 以显示 pipeline 提示
async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  rerouteError.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    // 执行成功后尝试刷新 pipeline 数据
    if (pipelineLabels[meta.key]) {
      await loadPipeline(row)
    }
    await reload()
    // 改航动作会改变位置占用，面板要跟着重算
    if (reroutePanels[meta.key]) {
      if (meta.key === 'voyage') rerouteTargetId.value = String(row.id)
      if (meta.key === 'reroute_request') {
        rerouteTargetId.value = String(row.id)
      }
      await loadReroutePanel()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

const stats = computed(() => {
  const targets: [string, string, string] = meta.metricStatuses ?? [
    '',
    meta.statuses[1],
    meta.statuses[meta.statuses.length - 1],
  ]
  const count = (status: string) =>
    rows.value.filter((row) => String(row.status) === status).length
  return [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: targets[1] ? count(targets[1]) : 0 },
    { label: meta.metrics[2], value: targets[2] ? count(targets[2]) : 0 },
  ]
})
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
</style>