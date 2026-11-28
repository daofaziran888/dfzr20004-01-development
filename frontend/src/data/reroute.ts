/** 改航候选视图的数据类型：与 /api/pipeline/route/{id}/reroute-candidates 返回一致。 */

export type ReroutePosition = {
  id: number
  位置编号: string
  capacity: string
  status: string | null
  free: boolean
  held_by: string
  receipt_no: string
}

export type RerouteCandidate = {
  备用航线: string
  可办时段: string
  可确认出发时刻: string
  positions: ReroutePosition[]
  剩余位置: number
  receipts: {
    回执编号: string
    船舶: string
    原排期: string
    确认出发时刻: string
    status: string
    position_id: number
  }[]
}

export type IssuedReceipt = {
  回执编号: string
  船舶: string
  备用航线: string
  原排期: string
  确认出发时刻: string
  status: string
  position_id: number
}

export type WaitingShip = {
  id: number
  申请编号: string
  船舶: string
  原排期: string
  position_id: number | null
  状态: string
  等候原因: string
}

export type RerouteCandidates = {
  found: boolean
  route_id: number
  原航线: string
  通航状态: string
  原线可通行: boolean
  candidates: RerouteCandidate[]
  issued_receipts: IssuedReceipt[]
  waiting_ships: WaitingShip[]
  free_position_count: number
}

export type RerouteState = {
  found: boolean
  voyage_id: number
  voyage_no: string
  original_route: string
  original_departure: string
  navigation_status: string
  confirmed_departure: string
  planned_line: string
  message: string
  blocked_reason: string
  receipt: {
    回执编号: string
    船舶: string
    原排期: string
    备用航线: string
    确认出发时刻: string
    status: string
  } | null
  active_receipt: RerouteState['receipt']
  waiting_requests: {
    id: number
    申请编号: string
    船舶: string
    状态: string
    等候原因: string
  }[]
}

export type ReroutePositionRow = {
  id: number
  status: string
  位置编号?: string
  原航线?: string
  备用航线?: string
  可办时段?: string
  可确认出发时刻?: string
  [field: string]: string | number | boolean | null | undefined
}
