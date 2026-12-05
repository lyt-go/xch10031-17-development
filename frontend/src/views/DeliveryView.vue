<template>
  <section class="page" data-module="delivery">
    <header class="page-head">
      <div>
        <h2>分段交付与工具领用</h2>
        <p class="page-desc">
          按实测区段导出交付凭条，保障队凭办理号领用工具；缺件回执同步回隔离带开设记录。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="delivery-refresh" type="button" @click="reload">刷新交付台账</button>
      </div>
    </header>

    <p v-if="state === 'error'" role="alert" class="error-text">
      交付台账读取失败：{{ errorMessage }}
      <button class="btn ghost" type="button" @click="reload">重试</button>
    </p>
    <p v-else-if="state === 'loading'" role="status">正在读取交付台账…</p>

    <template v-if="state === 'ready'">
      <div class="stat-row">
        <article v-for="card in statCards" :key="card.label" class="stat-card">
          <span class="stat-label">{{ card.label }}</span>
          <strong class="stat-value">{{ card.value }}</strong>
          <small class="stat-detail">{{ card.detail }}</small>
        </article>
      </div>

      <!-- 保障任务与交付批次 -->
      <div class="table-scroll"><table class="data-table" data-testid="delivery-rounds">
        <thead>
          <tr>
            <th>保障任务</th><th>火点</th><th>交付批次</th><th>导出号</th>
            <th>区段</th><th>可领</th><th>已签</th><th>缺件</th><th>签收</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="round in summary?.rounds ?? []" :key="round.task_no" :data-testid="`round-${round.task_no}`">
            <td>{{ round.task_no }}</td>
            <td>{{ round.fire_point }}</td>
            <td>{{ round.batch_no || '—' }}</td>
            <td>
              <button v-if="round.export_no" class="link" type="button"
                :data-testid="`open-doc-${round.export_no}`" @click="openDocument(round.export_no)">
                {{ round.export_no }}
              </button>
              <span v-else>未导出</span>
            </td>
            <td>{{ round.segments.join('、') }}</td>
            <td>{{ round.tool_summary.pending }}</td>
            <td>{{ round.tool_summary.signed }}</td>
            <td>{{ round.tool_summary.shortage }}</td>
            <td>{{ round.signed_by ? `${round.signed_by} ${round.signed_at}` : '未签收' }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`download-${round.task_no}`"
                :disabled="!round.export_no" @click="download(round.export_no)">
                重新下载凭条
              </button>
              <button class="link" type="button" :data-testid="`export-${round.task_no}`"
                :disabled="Boolean(round.export_no)" @click="doExport(round.task_no)">
                导出本次区段
              </button>
            </td>
          </tr>
          <tr v-if="!(summary?.rounds ?? []).length">
            <td colspan="10" class="empty-state">暂无保障任务，可先在隔离带开设登记中下达开设。</td>
          </tr>
        </tbody>
      </table></div>

      <p class="hint">
        同名「A段」分属不同火点时各出一份文件；<strong>导出号一经生成即封存</strong>，
        重新下载看到的就是当时交付的长度与工具。
      </p>

      <!-- 当前凭条 -->
      <section v-if="doc" class="doc-panel" data-testid="doc-panel">
        <header class="page-head">
          <div>
            <h3>{{ doc.doc_no }} · {{ doc.kind === 'supplement' ? '补报凭条' : '分段导出凭条' }}</h3>
            <p class="page-desc">
              {{ doc.fire_point }} ｜ 批次 {{ doc.batch_no }} ｜ 父凭条 {{ doc.parent_export_no || '—' }} ｜ 生成 {{ doc.created_at }}
            </p>
          </div>
          <div class="page-actions">
            <button class="btn" type="button" data-testid="download-query" @click="downloadFromQuery">
              按导出号重新下载
            </button>
            <button class="btn primary" type="button" data-testid="download-current" @click="download(doc.doc_no)">
              下载本凭条
            </button>
          </div>
        </header>

        <div class="table-scroll"><table class="data-table" data-testid="doc-tools">
          <thead>
            <tr>
              <th>区段</th><th>办理号</th><th>实测长度（米）</th><th>工具</th>
              <th>需求</th><th>已签</th><th>缺件</th><th>共用</th><th>保管人</th><th>本段操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="tool in doc.tools" :key="tool.id" :data-testid="`tool-${tool.id}`">
              <td>{{ tool.segment_name }}</td>
              <td>{{ segmentHandling(tool.segment_id) }}</td>
              <td>{{ segmentLength(tool.segment_id) }}</td>
              <td>{{ tool.tool_name }}</td>
              <td>{{ tool.required_qty }}</td>
              <td>{{ tool.claimed_qty }}</td>
              <td>{{ tool.shortage_qty }}</td>
              <td>{{ tool.shared ? `与${tool.shared_with}共用` : '—' }}</td>
              <td>{{ tool.holder }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`claim-${tool.segment_name}-${tool.tool_name}`"
                  @click="promptClaim(tool)">登记领用</button>
                <button class="link" type="button" :data-testid="`shortage-${tool.segment_name}-${tool.tool_name}`"
                  @click="promptShortage(tool)">缺件回执</button>
                <button class="link" type="button" v-if="tool.shortage_qty > 0"
                  :data-testid="`restock-${tool.segment_name}-${tool.tool_name}`"
                  @click="promptRestock(tool)">补件到货</button>
              </td>
            </tr>
            <tr v-if="!doc.tools.length">
              <td colspan="10" class="empty-state">本次批准交付的区段还没有待补工具。</td>
            </tr>
          </tbody>
        </table></div>

        <div class="page-actions">
          <button class="btn" type="button" data-testid="sign-receipt" @click="promptSign">签收存档</button>
          <button class="btn ghost" type="button" data-testid="supplement" @click="showSupplement = !showSupplement">
            {{ showSupplement ? '收起补报' : '补报实测长度 / 新增工具' }}
          </button>
        </div>

        <form v-if="showSupplement" class="analysis-form" data-testid="supplement-form" @submit.prevent="submitSupplement">
          <label>
            <span>补报区段</span>
            <select v-model="supplement.segment" :data-testid="'supplement-segment'">
              <option v-for="segment in doc.segments" :key="segment.id" :value="segment.segment_name">
                {{ segment.segment_name }}
              </option>
            </select>
          </label>
          <label>
            <span>实测长度（米）</span>
            <input v-model="supplement.length" data-testid="supplement-length" inputmode="numeric" />
          </label>
          <label>
            <span>新增共用工具</span>
            <input v-model="supplement.toolName" data-testid="supplement-tool" placeholder="可留空" />
          </label>
          <label>
            <span>共用区段</span>
            <input v-model="supplement.sharedWith" data-testid="supplement-shared-with" placeholder="如 A段" />
          </label>
          <label>
            <span>需求数量</span>
            <input v-model="supplement.qty" data-testid="supplement-qty" inputmode="numeric" />
          </label>
          <button class="btn primary" type="submit" data-testid="supplement-submit" :disabled="busy">提交补报</button>
        </form>
      </section>

      <!-- 保障员进度 -->
      <section class="doc-panel" data-testid="progress-panel">
        <header class="page-head">
          <div>
            <h3>区段领用进度</h3>
            <p class="page-desc">查某段能推进到哪一步，以及共用工具当前交给谁保管。</p>
          </div>
        </header>
        <form class="filter-bar" @submit.prevent="loadProgress">
          <label class="filter-item">
            <span>导出号</span>
            <input v-model="progressQuery.exportNo" data-testid="progress-export" placeholder="如 EXP-2026-0007" />
          </label>
          <label class="filter-item">
            <span>区段</span>
            <input v-model="progressQuery.segment" data-testid="progress-segment" placeholder="如 B段" />
          </label>
          <label class="filter-item">
            <span>查看人（保障员）</span>
            <input v-model="progressQuery.claimant" data-testid="progress-claimant" placeholder="如 陆岩" />
          </label>
          <button class="btn" type="submit" data-testid="progress-query">查询进度</button>
        </form>
        <div v-if="progress" class="progress-panel" data-testid="progress-result">
          <p>
            <strong>{{ progress.segment.segment_name }}</strong>（办理号 {{ progress.handling_no }}）
            · 状态 <span :data-testid="'progress-status'">{{ progress.progress.status }}</span>
            · 实测 {{ progress.segment.measured_length }} 米
          </p>
          <p>下一步：{{ progress.progress.next_step }}</p>
          <p>可领：{{ progress.progress.claimable_tools.join('、') || '无' }}</p>
          <p>已签出锁定：{{ progress.progress.locked_tools.join('、') || '无' }}</p>
          <p>待补件：{{ progress.progress.pending_restock }} 件；责任在 <strong>{{ progress.responsible }}</strong>（办理号 {{ progress.handling_no }} 在办）</p>
          <div v-for="item in progress.shared_holders" :key="item.tool_id" class="shared-row">
            共用工具 {{ item.tool_name }}（与{{ item.shared_with }}共用）由
            <strong>{{ item.custodian }}</strong> 保管；
            {{ item.claimable_now ? '本段可直接领用' : item.blocked_reason }}
          </div>
          <p class="hint" data-testid="claim-ownership">
            本段办理号 {{ progress.handling_no }} 名下领用：
            {{ progress.claims.map((c) => `${c.tool_name}→${c.custodian}`).join('、') || '无' }}；
            A段旧签领单独挂在 A段的办理号下，不随本段重新分配。
          </p>
        </div>
      </section>

      <!-- 隔离带视角 -->
      <section class="doc-panel">
        <header class="page-head">
          <div>
            <h3>隔离带开设 · 各段缺件</h3>
            <p class="page-desc">缺件回执写回开设记录，现场指挥可据此知道哪一段仍缺工具。</p>
          </div>
        </header>
        <div class="table-scroll"><table class="data-table" data-testid="fireline-view">
          <thead>
            <tr><th>任务</th><th>火点</th><th>区段</th><th>办理号</th><th>实测长度</th><th>状态</th><th>仍缺工具</th><th>备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in fireline" :key="`${row.task_no}-${row.segment_name}`">
              <td>{{ row.task_no }}</td>
              <td>{{ row.fire_point }}</td>
              <td>{{ row.segment_name }}</td>
              <td>{{ row.handling_no }}</td>
              <td>{{ row.measured_length }}</td>
              <td>{{ row.status }}</td>
              <td>{{ row.shortage_totals.map((s) => `${s.tool_name}×${s.shortage_qty}`).join('、') || '—' }}</td>
              <td>{{ row.note }}</td>
            </tr>
          </tbody>
        </table></div>
      </section>

      <!-- 签收存档查询 -->
      <section class="doc-panel" data-testid="signature-panel">
        <header class="page-head">
          <div>
            <h3>签收凭条查询</h3>
            <p class="page-desc">保障队已签收的旧清单仍可按导出号查当时的长度和工具。</p>
          </div>
        </header>
        <form class="filter-bar" @submit.prevent="loadSigned">
          <label class="filter-item">
            <span>导出号</span>
            <input v-model="signatureQuery" data-testid="signature-export" placeholder="如 EXP-2026-0007" />
          </label>
          <button class="btn" type="submit" data-testid="signature-query">查询签收记录</button>
        </form>
        <div v-if="signature" class="progress-panel" data-testid="signature-result">
          <p>
            {{ signature.export_no }} 由 {{ signature.signed_by }} 于 {{ signature.signed_at }} 签收。
          </p>
          <p v-for="segment in signature.snapshot?.segments ?? []" :key="segment.segment_id">
            {{ segment.segment_name }}：实测 {{ segment.measured_length }} 米，办理号 {{ segment.handling_no }}。
          </p>
          <p>
            工具：{{ (signature.snapshot?.tools ?? []).map((t) => `${t.segment_name}/${t.tool_name}×${t.required_qty}`).join('、') }}
          </p>
        </div>
      </section>
    </template>

    <div v-if="modal" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitModal">
        <h3>{{ modal.title }}</h3>
        <p class="page-desc">{{ modal.hint }}</p>
        <label v-for="field in modal.fields" :key="field.key" class="create-field">
          <span>{{ field.label }}</span>
          <input v-model="modal.values[field.key]" :data-testid="`modal-${field.key}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="modal = null">取消</button>
          <button class="btn primary" type="submit" data-testid="modal-submit" :disabled="busy">确认</button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>{{ statusMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  claimTool,
  downloadReceipt,
  exportTask,
  loadDeliverySummary,
  loadDocument,
  loadFirelineView,
  loadSegmentProgress,
  loadSignature,
  reportShortage,
  restockTool,
  signReceipt,
  supplementDocument,
} from '@/api/delivery'
import type {
  DeliveryDoc,
  DeliverySummary,
  DeliveryTool,
  FirelineRow,
  SegmentProgress,
  SignedDocument,
} from '@/api/delivery'

const state = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const statusMessage = ref('交付台账已就绪')
const busy = ref(false)
const summary = ref<DeliverySummary | null>(null)
const fireline = ref<FirelineRow[]>([])
const doc = ref<DeliveryDoc | null>(null)
const progress = ref<SegmentProgress | null>(null)
const signature = ref<SignedDocument | null>(null)
const showSupplement = ref(false)
const supplement = ref({ segment: '', length: '', toolName: '', sharedWith: '', qty: '1' })
const progressQuery = ref({ exportNo: 'EXP-2026-0007', segment: 'B段', claimant: '陆岩' })
const signatureQuery = ref('EXP-2026-0007')

type ModalField = { key: string; label: string }
type ModalState = {
  title: string
  hint: string
  fields: ModalField[]
  values: Record<string, string>
  submit: (values: Record<string, string>) => Promise<void>
}
const modal = ref<ModalState | null>(null)

const statCards = computed(() => {
  const stats = (summary.value?.stats ?? {}) as Record<string, number | string[]>
  return [
    { label: '保障任务', value: stats.task_count ?? 0, detail: '批次按火点隔离' },
    { label: '分段导出号', value: stats.export_count ?? 0, detail: '封存后内容不变' },
    { label: '补报凭条', value: stats.supplement_count ?? 0, detail: '补长度、补共用工具' },
    { label: '已签收', value: stats.signed_count ?? 0, detail: '可按导出号回查' },
    { label: '待补件工具', value: Array.isArray(stats.shortage_segments) ? stats.shortage_segments.length : 0, detail: '缺件回执未闭环' },
  ]
})



function segmentHandling(segmentId: number): string {
  const found = doc.value?.segments.find((s) => s.id === segmentId)
  if (found) return found.handling_no
  return progress.value?.segment.id === segmentId ? progress.value.handling_no : '—'
}
function segmentLength(segmentId: number): number | string {
  const segment = doc.value?.segments.find((s) => s.id === segmentId)
  return segment?.measured_length ?? '—'
}

async function downloadFromQuery() {
  const docNo = progressQuery.value.exportNo
  if (!docNo) {
    errorMessage.value = '请先填写导出号'
    return
  }
  await download(docNo)
}

async function reload() {
  state.value = 'loading'
  errorMessage.value = ''
  try {
    const [loadedSummary, loadedFireline] = await Promise.all([
      loadDeliverySummary(),
      loadFirelineView(),
    ])
    summary.value = loadedSummary
    fireline.value = loadedFireline
    if (!doc.value && loadedSummary.exports.length) {
      await openDocument(
        loadedSummary.exports[loadedSummary.exports.length - 1].doc_no,
        false,
      )
    }
    state.value = 'ready'
    statusMessage.value = `共 ${loadedSummary.stats.task_count} 个保障任务`
  } catch (error) {
    state.value = 'error'
    errorMessage.value = error instanceof Error ? error.message : '交付台账读取失败'
  }
}

async function openDocument(docNo: string, reloadAfter = true) {
  errorMessage.value = ''
  try {
    doc.value = (await loadDocument(docNo)).doc
    supplement.value = {
      segment: doc.value.segments[0]?.segment_name ?? '',
      length: String(doc.value.segments[0]?.measured_length ?? ''),
      toolName: '',
      sharedWith: doc.value.segments.find((s) => s.segment_name !== (doc.value?.segments[0]?.segment_name))?.segment_name ?? '',
      qty: '1',
    }
    progressQuery.value.exportNo = doc.value.parent_export_no || doc.value.doc_no
    signatureQuery.value = doc.value.parent_export_no || doc.value.doc_no
    if (reloadAfter) statusMessage.value = `已打开 ${docNo}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭条读取失败'
  }
}

async function doExport(taskNo: string) {
  const round = summary.value?.rounds.find((r) => r.task_no === taskNo)
  if (!round) return
  busy.value = true
  try {
    const result = await exportTask(Number(taskNo.split('-').pop()), {
      idempotency_key: exportKey(taskNo),
    })
    await reload()
    await openDocument(result.doc.doc_no, false)
    statusMessage.value = `已生成导出号 ${result.doc.doc_no}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  } finally {
    busy.value = false
  }
}

async function download(docNo: string) {
  try {
    const digest = await downloadReceipt(docNo)
    statusMessage.value = `${docNo} 凭条已下载（校验 ${digest.slice(0, 12)}）`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下载失败'
  }
}

function promptClaim(tool: DeliveryTool) {
  // 同一个弹窗内重试沿用同一幂等键：断线重发不会生成第二份领用。
  const retryKey = `claim-${tool.id}-${Date.now()}`
  modal.value = {
    title: `登记领用 · ${tool.segment_name}`,
    hint: `办理号 ${segmentHandling(tool.segment_id)}｜工具 ${tool.tool_name}${tool.shared ? `（与${tool.shared_with}共用，实物一件）` : ''}`,
    fields: [
      { key: 'claimant', label: '领用人' },
      { key: 'qty', label: '领用数量' },
    ],
    values: { claimant: '', qty: '1' },
    submit: async (values) => {
      await claimTool(docNo(), {
        for_segment: tool.segment_name,
        tool: tool.tool_name,
        claimant: values.claimant,
        qty: Number(values.qty || 1),
        idempotency_key: retryKey,
      })
      statusMessage.value = `${tool.tool_name} 已按${tool.segment_name}办理号登记领用`
    },
  }
}

function promptShortage(tool: DeliveryTool) {
  const retryKey = `shortage-${tool.id}-${Date.now()}`
  modal.value = {
    title: `缺件回执 · ${tool.segment_name}`,
    hint: `回执会写入隔离带开设记录，现场可看到该段仍缺工具。`,
    fields: [
      { key: 'shortage_qty', label: '缺件数量' },
      { key: 'reported_by', label: '回执人' },
      { key: 'reason', label: '原因' },
    ],
    values: { shortage_qty: '1', reported_by: '', reason: '' },
    submit: async (values) => {
      await reportShortage(docNo(), {
        for_segment: tool.segment_name,
        tool: tool.tool_name,
        shortage_qty: Number(values.shortage_qty || 1),
        reported_by: values.reported_by,
        reason: values.reason,
        idempotency_key: retryKey,
      })
      statusMessage.value = `${tool.segment_name} 缺件回执已提交`
    },
  }
}

function promptRestock(tool: DeliveryTool) {
  const retryKey = `restock-${tool.id}-${Date.now()}`
  modal.value = {
    title: `补件到货 · ${tool.segment_name}`,
    hint: `冲减缺件回执，恢复为可领用。`,
    fields: [{ key: 'qty', label: '补件数量' }],
    values: { qty: String(tool.shortage_qty || 1) },
    submit: async (values) => {
      await restockTool(docNo(), {
        for_segment: tool.segment_name,
        tool: tool.tool_name,
        qty: Number(values.qty || 1),
        idempotency_key: retryKey,
      })
      statusMessage.value = `${tool.tool_name} 补件已登记`
    },
  }
}

function promptSign() {
  const retryKey = `sign-${docNo()}-${Date.now()}`
  modal.value = {
    title: `签收存档 · ${docNo()}`,
    hint: '签收后封存当时的长度和工具，后续仍可按导出号回查。',
    fields: [{ key: 'signed_by', label: '签收人' }],
    values: { signed_by: '' },
    submit: async (values) => {
      await signReceipt(docNo(), { signed_by: values.signed_by, idempotency_key: retryKey })
      statusMessage.value = `${docNo()} 已签收存档`
    },
  }
}

async function submitModal() {
  if (!modal.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    await modal.value.submit(modal.value.values)
    modal.value = null
    await reload()
    await openDocument(docNo(), false)
    await loadProgress()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function submitSupplement() {
  busy.value = true
  errorMessage.value = ''
  try {
    const body: Record<string, unknown> = {
      segments: [{ segment_id: segmentIdByName(supplement.value.segment), measured_length: Number(supplement.value.length) }],
    }
    if (supplement.value.toolName.trim()) {
      body.tools = [{
        segment_id: segmentIdByName(supplement.value.segment),
        tool_name: supplement.value.toolName.trim(),
        required_qty: Number(supplement.value.qty || 1),
        shared_with: supplement.value.sharedWith.trim(),
      }]
    }
    body.idempotency_key = `supp-${docNo()}-${JSON.stringify({
      segment: supplement.value.segment,
      length: supplement.value.length,
      tool: supplement.value.toolName,
      shared: supplement.value.sharedWith,
      qty: supplement.value.qty,
    })}`
    const result = await supplementDocument(docNo(), body)
    showSupplement.value = false
    await reload()
    await openDocument(result.doc.doc_no, false)
    statusMessage.value = `已生成补报凭条 ${result.doc.doc_no}`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补报失败'
  } finally {
    busy.value = false
  }
}

function exportKey(taskNo: string): string {
  const storageKey = `delivery-export-${taskNo}`
  let key = ''
  try {
    key = window.localStorage.getItem(storageKey) ?? ''
    if (!key) {
      key = `export-${taskNo}-${Date.now()}`
      window.localStorage.setItem(storageKey, key)
    }
  } catch {
    key = `export-${taskNo}-${Date.now()}`
  }
  return key
}

function segmentIdByName(name: string): number {
  return doc.value?.segments.find((s) => s.segment_name === name)?.id ?? 0
}

function docNo(): string {
  return doc.value?.doc_no ?? ''
}

async function loadProgress() {
  errorMessage.value = ''
  try {
    progress.value = await loadSegmentProgress(
      progressQuery.value.exportNo,
      progressQuery.value.segment,
      progressQuery.value.claimant,
    )
    statusMessage.value = `${progress.value.segment.segment_name}状态：${progress.value.progress.status}`
  } catch (error) {
    progress.value = null
    errorMessage.value = error instanceof Error ? error.message : '进度查询失败'
  }
}

async function loadSigned() {
  errorMessage.value = ''
  try {
    signature.value = await loadSignature(signatureQuery.value)
  } catch (error) {
    signature.value = null
    errorMessage.value = error instanceof Error ? error.message : '签收查询失败'
  }
}

onMounted(async () => {
  await reload()
  await loadProgress()
})
</script>

<style scoped>
.doc-panel {
  margin-top: 26px;
  padding: 16px 18px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: #fff;
}
.doc-panel h3 {
  margin: 0 0 4px;
  font-size: 17px;
}
.hint {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}
.progress-panel {
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.8;
}
.shared-row {
  padding: 6px 10px;
  margin-top: 6px;
  background: #f5f7ef;
  border-radius: 6px;
}
.stat-detail {
  display: block;
  font-size: 12px;
  color: var(--muted);
  font-weight: normal;
  margin-top: 2px;
}
</style>
