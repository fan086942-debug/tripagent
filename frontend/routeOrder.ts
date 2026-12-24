// Compare reversals of contiguous stops while keeping the two endpoints fixed.
export interface Coordinate { latitude:number; longitude:number }
function km(a:Coordinate,b:Coordinate) {
  const rad=Math.PI/180
  const h=Math.sin((b.latitude-a.latitude)*rad/2)**2+
    Math.cos(a.latitude*rad)*Math.cos(b.latitude*rad)*Math.sin((b.longitude-a.longitude)*rad/2)**2
  return 12742*Math.asin(Math.min(1,Math.sqrt(h)))
}
export function suggestOrder(names:string[],points:Map<string,Coordinate>,origin:string,home:string){
  const length=(route:string[])=>{
    const path=[origin,...route,home].filter(Boolean)
    return path.slice(1).reduce((sum,name,i)=>sum+km(points.get(path[i])!,points.get(name)!),0)
  }
  const before=length(names)
  let order=names, best=before
  for(let pass=0;pass<names.length;pass++){
    const previous=order
    for(let i=0;i<names.length-1;i++) for(let j=i+2;j<=names.length;j++){
      const trial=[...previous.slice(0,i),...previous.slice(i,j).reverse(),...previous.slice(j)]
      const distance=length(trial)
      if(distance<best-1){best=distance;order=trial}
    }
    if(previous===order) break
  }
  return {order,saved:Math.round(before-best)}
}
