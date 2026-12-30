// Linux rchar counts bytes returned to the process by read-like calls, including
// page-cache hits, auxiliary files and sockets. It is not physical disk traffic.
import {readFileSync,statSync} from 'node:fs'

export function watchReads(pid,log){
  const journalBytes=statSync(log).size
  function bytes(){
    const io=readFileSync('/proc/'+pid+'/io','utf8')
    const value=Number(io.match(/^rchar:\s+(\d+)$/m)?.[1])
    if(!Number.isSafeInteger(value))throw Error('Missing or invalid viewer rchar')
    return value
  }
  const initial=bytes()
  return ()=>({journalBytes,viewerReadBytes:bytes()-initial})
}
