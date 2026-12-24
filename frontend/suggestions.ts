import regions from '../regions.json'
type Suggestion = {city:string, themes:string[], description:string, cues:string[]}
const cities: Record<string,string[]> = regions
const regionName = (text:string) => text.trim().replace(/(省|(?:维吾尔|回族|壮族)?自治区)$/,'')
export function regionOf(text:string) {
  const name=regionName(text)
  return Object.hasOwn(cities,name) ? name : ''
}
const routes:Record<string,string>={
  '重庆':'沿山城步道走街串巷，傍晚到江边看夜景。坡道和台阶较多。',
  '乐山':'以大佛和江景为主，留半天沿老街尝当地小吃。',
  '乌鲁木齐':'先逛新疆维吾尔自治区博物馆，再去大巴扎尝当地小吃。',
  '喀什':'走进喀什古城，在老茶馆歇脚，沿街看看手工艺作坊。',
  '吐鲁番':'从坎儿井认识绿洲，再去交河故城看遗址。'
}
export function regionalChoices(region:string) {
  return (cities[region] || []).map(city=>({city,description:routes[city] || destinations.find(d=>d.city===city)?.description || ''}))
}

const destinations:Suggestion[] = [
  {city:'厦门',themes:['自然','摄影'],description:'沿环岛路挑一段看海，傍晚留给沙坡尾的老街和渔港。',cues:['海','沙滩','海滩','海边','岛屿']},
  {city:'青岛',themes:['摄影','美食'],description:'上午沿老城街巷散步，下午去海边，晚餐留给当地海鲜。',cues:['海','沙滩','海鲜','老城']},
  {city:'成都',themes:['美食','文化'],description:'上午逛武侯祠，下午去茶馆坐坐，再到锦里尝小吃。',cues:['川剧','火锅','小吃','茶馆','三国']},
  {city:'京都',themes:['文化','自然'],description:'从东山的寺院走到小巷，挑一间庭院坐坐，减少跨区折返。',cues:['庭院','寺院','安静','赏枫','散步']},
  {city:'巴黎',themes:['文化','摄影'],description:'沿塞纳河选一间博物馆，再用半天逛左岸的书店和咖啡馆。',cues:['艺术','博物馆','展览','画展']},
  {city:'东京',themes:['美食','文化'],description:'把浅草的老店和隅田川散步放在一起，晚上再去吃居酒屋料理。',cues:['日料','街巷','夜景','拉面']},
  {city:'新加坡',themes:['摄影','自然'],description:'上午逛植物园，傍晚沿滨海湾散步拍夜景。',cues:['植物','动物园','滨海湾']},
  {city:'黄山',themes:['自然','摄影'],description:'留一个完整白天看山景，再安排半天逛徽州老街。',cues:['山','爬山','徒步','登山']},
  {city:'大理',themes:['自然','文化'],description:'在洱海边挑一小段骑行，另一半时间留给古城和村落。',cues:['山','湖','古城','骑行','放空']}
]

export function recommend(text:string, themes:string[]) {
  return destinations.map(item=>{
    const hits=item.cues.filter(word=>text.includes(word))
    const score=(hits.length ? 10 : 0)+item.themes.filter(tag=>themes.includes(tag)).length
    return {...item,score}
  }).sort((a,b)=>b.score-a.score).slice(0,2)
}

export function cityFrom(text:string, parsed?:string) {
  const clean=text.trim().replace(/(?:[一二两三四五六七八九十0-9]+\s*(?:天|日游|周(?!末)|个?星期)|半个?月)/g,' ').trim()
  // Keep explicit administrative qualifiers before matching a city substring.
  const specific=(parsed || clean).match(/^(?:[一二两三四五六七八九十0-9]+个?人)?(?:周末)?(?:想去|去)?([一-鿿]{2,30}?(?:区|县|市))(?=玩|游|旅|[，,。 ]|$)/)
  if(specific) return specific[1]
  const village=(parsed || clean).match(/^(?:[一二两三四五六七八九十0-9]+个?人)?(?:周末)?(?:想去|去)?([一-鿿]{1,45}(?:镇|乡|寨|村|街道|县))(?=玩|游|旅|[，,。 ]|$)/)
  if(village) return village[1]
  const cityWithActivity=clean.match(/^(?:[一二两三四五六七八九十0-9]+个?人)?(?:周末)?(?:想去|去)?([一-鿿]{2,7}?)[，, ]*想?看(?:雪山|湖|瀑布|峡谷|草原|冰川)/)
  if(cityWithActivity && !/想|周末|假期|地方|适合|推荐/.test(cityWithActivity[1])) return cityWithActivity[1]
  const region=Object.keys(cities).find(name=>clean.includes(name) && !clean.includes('不去'+name))
  if(region) {
    const city=cities[region].find(name=>clean.includes(name))
    if(city) return clean.includes(region+city) || clean.includes(region+'省'+city) ? region+city : city
    const tail=clean.split(region)[1].replace(/^(?:省|(?:维吾尔|回族|壮族)?自治区)/,'')
    if(/^(?:$|[，,。\s\d一二三四五两]|玩|游|旅游|旅行|看|自由行|自驾|度假|攻略|出发)/.test(tail)) return region
  }
  const named=destinations.find(item=>clean.includes(item.city))
  if(named && !clean.includes('不去'+named.city)) return named.city
  const prefix=clean.match(/^([\u4e00-\u9fa5]{2,7}?)(?=\s*[，, ]|$)/)
  const city=(parsed || prefix?.[1] || clean).replace(/(逛逛|游玩|玩|旅行|旅游|度假).*$/,'').trim()
  if(/哪|想|不去|周末|假期|海边|海岛|看海|海滩|沙滩|爬山|徒步|放松|亲子|美食|摄影|文化|自然|随便|附近|旅行|度假|城市|孩子|散步|吃|预算|个人|拍照|喜欢|适合|推荐|^看|^去|慢游|安静|[。！？；]/.test(city)) return ''
  return /^[\p{L} .,'，·-]{2,55}$/u.test(city) ? city : ''
}

export function advice(city:string, themes:string[]) {
  if(!themes.length && Object.hasOwn(routes,city)) return routes[city]
  const entry=destinations.find(item=>item.city===city)
  const tips:Record<string,string>={
    '自然':'优先挑选当地有代表性的自然风光，给沿途观景留出时间。',
    '文化':'优先走访历史遗迹、老街和地方博物馆，了解当地的生活与传统。',
    '美食':'用当地午餐串起前后两站，留出找店和等位的时间。',
    '摄影':'按当天日照挑选拍摄地点和时间，给取景留出空档。'
  }
  if(themes.includes('摄影')) return (themes.includes('自然') && themes.includes('文化') ? '兼顾风景与街巷。' : themes.includes('自然') ? '优先拍山水和自然风光。' : themes.includes('文化') ? '优先拍古建和街巷光影。' : '')+tips['摄影']
  if(themes.includes('自然') && themes.includes('文化')) return '兼顾自然风光与地方文化，把沿途风景和历史街区串在一起。'
  if(themes.includes('自然')) return tips['自然']
  if(themes.includes('文化')) return tips['文化']
  if(entry && (!themes.length || themes.every(t=>entry.themes.includes(t)))) return entry.description
  return themes.slice(0,2).map(t=>tips[t]).join('') || '先围绕一个街区慢慢逛，把附近的景点和午餐连起来。'
}
