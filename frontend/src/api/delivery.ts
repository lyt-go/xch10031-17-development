import { request } from './client'

export type DeliveryTool = {
  id: number
  tool_name: string
  equipment_type: string
  required_qty: number
  claimed_qty: number
  shortage_qty: number
  remaining_qty: number
  shared: boolean
  shared_with: string
  custodian: string
  holder: string
  status: string
  segment_id: number
  segment_name: string
  claims: DeliveryClaim[]
}

export type DeliverySegment = {
  id: number
  task_no: string
  fire_point: string
  segment_name: string
  measured_length: number
  handling_no: string
  custodian: string
  status: string
  source: string
  note?: string
}

export type DeliveryClaim = {
  id: number
  claim_no: string
  segment_id: number
  segment_name: string
  handling_no: string
  tool_name: string
  qty: number
  claimant: string
  custodian: string
  status: string
  created_at: string
}

export type DeliveryShortage = {
  id: number
  receipt_no: string
  segment_id: number
  segment_name: string
  handling_no: string
  tool_name: string
  shortage_qty: number
  reason: string
  reported_by: string
  status: string
  created_at: string
}

export type DeliveryDoc = {
  doc_no: string
  kind: 'export' | 'supplement'
  parent_export_no?: string
  batch_export_no: string
  task_no: string
  batch_no: string
  fire_point: string
  created_at?: string
  segment_ids: number[]
  segments: DeliverySegment[]
  tools: DeliveryTool[]
  content: string
  digest: string
}

export type DeliveryRound = {
  task_no: string
  fire_point: string
  status: string
  export_no: string
  batch_no: string
  doc_nos: string[]
  segments: string[]
  signed_by: string
  signed_at: string
  tool_summary: { total: number; signed: number; pending: number; shortage: number }
}

export type DeliverySummary = {
  ok: boolean
  tasks: Record<string, unknown>[]
  exports: DeliveryDoc[]
  supplements: DeliveryDoc[]
  signatures: Record<string, unknown>[]
  open_shortages: DeliveryShortage[]
  rounds: DeliveryRound[]
  stats: Record<string, unknown>
}

export type HandlingRecord = {
  handling_no: string
  segment_name: string
  issued_to: string
  issued_at: string
  status: string
  responsibility: string
}

export type SegmentProgress = {
  ok: boolean
  export_no: string
  task_no: string
  handling_no: string
  responsible: string
  handling: HandlingRecord | null
  segment: DeliverySegment
  handling_claim: DeliveryClaim | null
  claims: DeliveryClaim[]
  open_shortages: DeliveryShortage[]
  shortages: DeliveryShortage[]
  tools: DeliveryTool[]
  shared_holders: {
    tool_id: number
    tool_name: string
    owned_by_segment: string
    shared_with: string
    custodian: string
    status: string
    claimable_now: boolean
    blocked_reason: string
  }[]
  progress: {
    status: string
    next_step: string
    claimable_tools: string[]
    locked_tools: string[]
    pending_restock: number
  }
}

export type FirelineRow = {
  task_no: string
  fire_point: string
  segment_name: string
  handling_no: string
  measured_length: number
  export_no: string
  status: string
  tools: DeliveryTool[]
  claims: DeliveryClaim[]
  shortages: DeliveryShortage[]
  open_shortages: DeliveryShortage[]
  shortage_totals: { tool_name: string; shortage_qty: number; receipt_nos: string[] }[]
  note: string
  fireline_entry_id: number
}

export type SignedSnapshot = {
  export_no: string
  batch_no: string
  fire_point: string
  segments: {
    segment_id: number
    segment_name: string
    measured_length: number
    handling_no: string
    custodian: string
  }[]
  tools: {
    segment_id: number
    segment_name: string
    tool_name: string
    required_qty: number
    claimed_qty: number
    shortage_qty: number
    shared: boolean
    custodian: string
  }[]
}

export type SignedDocument = {
  ok: boolean
  export_no: string
  signed_by: string
  signed_at: string
  digest: string
  snapshot: SignedSnapshot
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = await response.json()
  if (!response.ok) {
    const detail = payload?.detail
    const message = typeof detail === 'string' ? detail : detail?.message
    throw new Error(message || `交付接口返回 ${response.status}`)
  }
  return payload as T
}

export function loadDeliverySummary() {
  return call<DeliverySummary>('/api/delivery/summary')
}

export function loadFirelineView() {
  return call<FirelineRow[]>('/api/delivery/fireline')
}

export function loadDocument(docNo: string) {
  return call<{ ok: boolean; doc: DeliveryDoc }>(`/api/delivery/documents/${encodeURIComponent(docNo)}`)
}

export function loadSegmentProgress(docNo: string, segment: string, claimant?: string) {
  const query = claimant ? `?claimant=${encodeURIComponent(claimant)}` : ''
  return call<SegmentProgress>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/segments/${encodeURIComponent(segment)}${query}`,
  )
}

export function loadToolHolders(docNo: string, tool: string, claimant?: string) {
  const query = claimant ? `?claimant=${encodeURIComponent(claimant)}` : ''
  return call<Record<string, unknown>>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/tools/${encodeURIComponent(tool)}${query}`,
  )
}

export function loadSignature(docNo: string) {
  return call<SignedDocument>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/signature`,
  )
}

export function exportTask(taskId: number, body: Record<string, unknown>) {
  return call<{ ok: boolean; doc: DeliveryDoc; replay: boolean }>(
    `/api/delivery/tasks/${taskId}/export`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function supplementDocument(docNo: string, body: Record<string, unknown>) {
  return call<{ ok: boolean; doc: DeliveryDoc; replay: boolean }>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/supplements`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function claimTool(docNo: string, body: Record<string, unknown>) {
  return call<Record<string, unknown>>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/claims`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function reportShortage(docNo: string, body: Record<string, unknown>) {
  return call<Record<string, unknown>>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/shortages`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function restockTool(docNo: string, body: Record<string, unknown>) {
  return call<Record<string, unknown>>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/restock`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function signReceipt(docNo: string, body: Record<string, unknown>) {
  return call<Record<string, unknown>>(
    `/api/delivery/documents/${encodeURIComponent(docNo)}/sign`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

/** 重新下载原分段导出凭条；凭证内容由导出号封存，下载即当时版本。 */
export async function downloadReceipt(docNo: string): Promise<string> {
  const response = await request(`/api/delivery/documents/${encodeURIComponent(docNo)}/receipt`)
  if (!response.ok) throw new Error('凭条下载失败')
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${docNo}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
  return response.headers.get('X-Receipt-Digest') ?? ''
}
