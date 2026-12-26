import {ref,nextTick,type Ref,onScopeDispose} from 'vue'
import type {Job, Revision} from './types'
import {api, explain, Clarification} from './useApi'

export function useJobs(load:(id:string,latest:boolean)=>Promise<void>,error:Ref<string>,message:Ref<string>) {
const working=ref(false), jobId=ref(''), progress=ref('')
const retry=ref<{id:string;revision?:Revision}|null>(null)
const phase=ref(-1), question=ref('')
let disposed=false
onScopeDispose(()=>{ disposed=true })
async function action(fn:()=>Promise<void>) {
  if(working.value) return
  question.value=''
  working.value=true
  error.value=message.value=progress.value=''
  retry.value=null
  try {await fn()}
  catch(e) {
    if(e instanceof Clarification) question.value=e.message
    else {error.value=explain(e);window.scrollTo(0,0)}
  }
  finally {phase.value=-1;working.value=false;jobId.value=''}
}
async function poll(id:string) {
  jobId.value=id
  while(!disposed) {
    const job=await api<Job>('jobs/'+id)
    if(disposed) return
    progress.value=job.message
    phase.value=Math.max(phase.value,/安排|组合|预算/.test(job.message)?3:
      /车程|交通|时段|路程/.test(job.message)?2:/景点|筛选|周边/.test(job.message)?1:0)
    if(job.status!=='running') {
      if(job.status==='failed' && job.revision && job.message.endsWith('？')){
        question.value=job.message
        break
      }
      await load(job.trip,job.status==='done')
      if(job.status!=='done') {
        retry.value={id:job.trip,revision:job.revision?JSON.parse(job.revision):null}
        error.value=!job.revision && job.message.includes('排程冲突') ?
          '上次未生成行程，出行条件已保留。可以直接重试。' : job.message
      }
      break
    }
    await new Promise(resolve=>setTimeout(resolve,400))
  }
}
async function submit(id:string, revision?:Revision) {
  phase.value=0
  progress.value='正在准备路线'
  await nextTick()
  const job=await api<{id:string}>('trips/'+id+(revision?'/revise':'/generate'),revision||{})
  window.scrollTo(0,0)
  await poll(job.id)
}
async function cancel() {
  try {await api('jobs/'+jobId.value+'/cancel',{})} catch {error.value='取消请求失败，请重试。'}
}
return {question,working,jobId,retry,phase,progress,action,poll,submit,cancel}
}
