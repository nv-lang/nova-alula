// Compares observed simulation steps of two results, field by field. Causes are not compared.
const FIELDS=['from','to','transition','rows','orders']

export function canonical(value){
  if(Array.isArray(value)) return '['+value.map(canonical).join(',')+']'
  if(value&&typeof value==='object')
    return '{'+Object.keys(value).sort().map((key)=>JSON.stringify(key)+':'+canonical(value[key])).join(',')+'}'
  return JSON.stringify(value)??String(value)
}

export function differing(stepA,stepB){
  return FIELDS.filter((field)=>canonical(stepA[field])!==canonical(stepB[field]))
}

export function compareBranches(a,b){
  const stepsA=a.steps??[],stepsB=b.steps??[]
  const common=Math.min(stepsA.length,stepsB.length)
  for(let index=0;index<common;index++){
    const fields=differing(stepsA[index],stepsB[index])
    if(fields.length)return {kind:'different',index,fields}
  }
  return {kind:common===stepsA.length&&common===stepsB.length?'equal':'prefix',
    index:common,fields:[]}
}
