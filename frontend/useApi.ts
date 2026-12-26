export class Clarification extends Error {}

export async function api<T>(path:string, data?:unknown, method=data===undefined?'GET':'POST'):Promise<T> {
  const response=await fetch('/api/'+path,data===undefined?{method}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
  if(response.status===401 && path!=='session') window.dispatchEvent(new Event('session-expired'))
  const value=await response.json()
  if(response.status===422 && value.code==='clarification') throw new Clarification(value.detail)
  if(!response.ok) throw new Error(typeof value.detail==='string'?value.detail:'请检查出行条件，人数、天数和预算需在范围内。')
  return value
}

export function explain(e:unknown) {
  return e instanceof Error && e.message!=='Failed to fetch' ? e.message : '服务连接中断，请检查本地服务后重试。'
}
