import type {Trip,Day} from './types'

const locations:Record<string,[number,number,string]>={
  安顺廊桥:[30.6446,104.0826,'chengdu'],
  大慈寺:[30.657,104.08141,'daci'],
  太古里:[30.6558,104.081,'taikoo'],
  春熙路:[30.6577,104.0759,'chunxi'],
  成都大熊猫繁育研究基地:[30.73861,104.14194,'panda'],
  文殊院:[30.67755,104.06988,'wenshu'],
  人民公园:[30.6595,104.0549,'renmin'],
  杜甫草堂:[30.66278,104.02611,'dufu'],
  武侯祠:[30.645,104.047,'wuhou'],
  锦里古街:[30.64848,104.04738,'jinli'],
  东京塔:[35.65858,139.74543,'tokyo'],
  增上寺:[35.65742,139.74828,'zojo'],
  滨离宫恩赐庭园:[35.6597,139.7635,'hama'],
  台场海滨公园:[35.6298,139.7753,'odaiba'],
  浅草寺:[35.71472,139.79675,'senso'],
  上野公园:[35.71222,139.77111,'ueno'],
  阿美横町:[35.7096,139.7746,'ameya'],
  明治神宫:[35.67611,139.69917,'meiji'],
  表参道:[35.6676,139.7089,'omote'],
  涩谷十字路口:[35.6595,139.70056,'shibuya']
}
function location(name:string){
  const [latitude,longitude,slug]=locations[name]
  return {latitude,longitude,id:(slug==='chengdu'||slug==='tokyo'?'sample-':'case-')+slug}
}
type Stop=[name:string,start:number,end:number,activity:string]
function day(n:number,summary:string,walk:number,stops:Stop[]):Day {
  return {day:n,date:'2027-05-1'+(5+n),summary,walk,
    items:stops.map(([name,start,end,activity],i)=>({
      key:n+'-'+i,start,end,activity,reason:activity,
      place:{...location(name),name,minutes:end-start,category:'景点',source:'旅行案例',opening_note:'出行前请核对开放时间'}
    }))}
}

export function sampleTrip(id:string):Trip | undefined {
  if(id!=='sample-chengdu' && id!=='sample-tokyo') return
  const cn=id==='sample-chengdu'
  const destination=cn?'成都':'东京'
  const days=cn?[
    day(1,'锦江河畔与老街',3.2,[
      ['安顺廊桥',570,630,'从沿河步道看廊桥倒影'],
      ['大慈寺',660,720,'走进庭院，看看古寺建筑'],
      ['太古里',810,930,'在街巷里逛店、喝咖啡'],
      ['春熙路',990,1110,'沿步行街闲逛，品尝川味小吃']]),
    day(2,'熊猫与茶馆',4.5,[
      ['成都大熊猫繁育研究基地',480,690,'清晨观察大熊猫活动'],
      ['文殊院',810,900,'漫步红墙竹影之间'],
      ['人民公园',960,1050,'在茶馆坐下喝一碗盖碗茶']]),
    day(3,'草堂与三国旧迹',3.6,[
      ['杜甫草堂',540,660,'沿竹径参观草堂和诗史堂'],
      ['武侯祠',810,930,'走过红墙夹道，了解三国历史'],
      ['锦里古街',960,1080,'逛民俗店铺，尝一份三大炮']])
  ]:[
    day(1,'东京塔与海湾',3.8,[
      ['东京塔',540,630,'从展望台俯瞰东京街区'],
      ['增上寺',660,720,'拍摄寺院与东京塔同框的景色'],
      ['滨离宫恩赐庭园',810,930,'沿潮入之池散步'],
      ['台场海滨公园',1020,1140,'在海湾边看彩虹大桥亮灯']]),
    day(2,'浅草与上野',4.2,[
      ['浅草寺',540,660,'从雷门穿过仲见世商店街'],
      ['上野公园',780,870,'沿不忍池散步'],
      ['阿美横町',900,1020,'在车站旁的小店尝街头美食']]),
    day(3,'代代木林荫与涩谷街头',4,[
      ['明治神宫',540,660,'沿林间参道走到主殿'],
      ['表参道',780,900,'沿街欣赏建筑与橱窗设计'],
      ['涩谷十字路口',960,1080,'从车站附近看街头人潮']])
  ]
  return {id,active:id,settings:{destination,days:days.length,start:days[0].date,travelers:2,
    budget:cn?3000:6000,landscape:'',stay:'舒适酒店',rooms:1,nightly:null,fare:null,
    arrival:'待定',departure:'待定',mobility:'公共交通',themes:['文化','美食','摄影'],pace:'适中',walk_limit:null,must:[],avoid:[]},
    versions:[{id,base:null,city:{name:destination,demo:true,country_code:cn?'CN':'JP'},days,changes:[],
      stay_plan:{selected:0,options:[],incoming:'待定',outgoing:'待定',target:cn?'春熙路附近':'上野站附近',
        allocation:{stay:cn?1000:2400,food:cn?900:1500,tickets:cn?400:800,local:cn?300:700,
          reserve:cn?400:600,fare:0,nights:2,rooms:1,per_room:cn?500:1200,warnings:['案例时间及费用仅供参考，往返交通另计。']}}}]}
}
