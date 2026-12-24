import {ref, type Ref} from 'vue'
import {api, explain} from './useApi'
import type {Trip,Summary} from './types'

export function useHistory(trip:Ref<Trip|null>, working:Ref<boolean>, reset:()=>void, lastKey:string){
const history=ref<Summary[]>([])
async function refresh(){history.value=await api<Summary[]>('trips')}
const deleting=ref(''), deleteError=ref('')
async function removeTrip(id:string) {
  if(working.value || deleting.value!==id) return
  working.value=true
  try {
    await api('trips/'+id,undefined,'DELETE')
    history.value=history.value.filter(row=>row.id!==id)
    if(trip.value?.id===id) reset()
    else if(localStorage.getItem(lastKey)===id) localStorage.removeItem(lastKey)
    deleting.value=''
  } catch(e) {deleteError.value=explain(e)}
  finally {working.value=false}
}

return {history,deleting,deleteError,refresh,removeTrip}
}
