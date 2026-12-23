type Point = { latitude?:number|null, longitude?:number|null, name?:string }

function coords(p?:Point) {
  const lat=p?.latitude, lon=p?.longitude
  return typeof lat==='number' && typeof lon==='number' && Math.abs(lat)<=90 && Math.abs(lon)<=180
    ? lat+','+lon : ''
}

export function mapLink(point:Point) {
  return googleSearch(coords(point) || point.name || '')
}

function googleSearch(query:string) {
  return 'https://www.google.com/maps/search/?'+new URLSearchParams({api:'1',query})
}

// Saved versions can contain Amap searches. Reuse the original local query only.
export function searchLink(url:string, fallback:string) {
  const params=new URLSearchParams(url?.split('?')[1])
  return googleSearch(params.get('query') || params.get('keyword') || fallback)
}

type MapEntry = {label:string, name:string, url:string, optional?:boolean, search?:boolean}

export function dayMap(day:any,hotel:any,dayIndex:number,days:number,settings:any={}) {
  const entries:MapEntry[]=[]
  const stops:{coordinates:string,name:string}[]=[]
  function add(label:string,point?:Point,optional=false) {
    const coordinates=coords(point)
    if(!coordinates || !point?.name) return false
    entries.push({label,name:point.name,url:mapLink(point),optional})
    if(!optional && stops.at(-1)?.coordinates!==coordinates) stops.push({coordinates,name:point.name})
    return true
  }
  function meal(label:string,food:any,venue?:Point) {
    if(!food) return
    const routed=add(label,food.recommended) || add(label,venue)
    for(const other of food.matches || []) {
      if(other.name!==food.recommended?.name && other.name!==venue?.name) add(label+'备选',other,true)
    }
    if(routed) return
    const name=(food.area || '')+'找餐厅'
    entries.push({label,name,url:searchLink(food.search_url,(food.area || settings.destination)+' 餐厅'),search:true})
  }
  // Search areas and optional walks are useful map links, never fixed waypoints.
  const base=hotel?.area_only ? undefined : hotel
  if(dayIndex>0) add('出发',base)
  for(const item of day.items) {
    if(item.food) meal('午餐',item.food,item.place)
    else if(!item.flexible) add('景点',item.place)
    if(item.walk_stop) add('顺路',item.walk_stop,true)
  }
  if(day.lunch && !day.items.some((item:any)=>item.food)) meal('午餐',day.lunch)
  const dinner=hotel?.dinners?.[dayIndex] || day.dinner
  if(dinner?.home_first && dayIndex<days-1) add('回住处',base)
  meal('晚餐',dinner)
  const evening=hotel?.evenings?.[dayIndex] ?? day.evening
  if(evening?.place && !evening.continuation) add('夜游',evening.place,!evening.required)
  if(dayIndex<days-1 && (!dinner?.home_first || dinner.recommended || evening?.place)) add('住宿',base)

  const links:{url:string,label:string}[]=[]
  // Mobile Google Maps URLs support three intermediate waypoints per segment.
  const transit=settings.mobility==='公共交通'
  const driving=['自驾','打车'].includes(settings.mobility) ||
    (settings.mobility==='智能推荐' && [settings.arrival,settings.departure].includes('自驾'))
  const size=transit?1:4
  for(let i=0;i<stops.length-1;i+=size) {
    const part=stops.slice(i,i+size+1).map(p=>p.coordinates)
    const params=new URLSearchParams({api:'1',origin:part[0],destination:part[part.length-1]})
    if(transit || driving) params.set('travelmode',transit?'transit':'driving')
    if(part.length>2) params.set('waypoints',part.slice(1,-1).join('|'))
    const label=stops.length<=size+1 ? '在 Google 地图查看路线' :
      stops[i].name+' → '+stops[i+part.length-1].name
    links.push({url:'https://www.google.com/maps/dir/?'+params,label})
  }
  return {entries,links}
}
