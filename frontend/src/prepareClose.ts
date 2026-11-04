type ClosingStore = {
 getState: () => {dirty:boolean;saving:boolean;saveReview:(draft:boolean,silent?:boolean)=>Promise<boolean>};
};
export async function savePendingReview(store:ClosingStore, timeoutMs=20000):Promise<boolean>{
 const deadline=Date.now()+timeoutMs;
 try{
  while(Date.now()<deadline){
   const s=store.getState();
   if(s.saving){await new Promise(r=>setTimeout(r,40));continue;}
   if(!s.dirty)return true;
   if(!await s.saveReview(true,false))return false;
  }
  return false;
 }catch{return false;}
}

export {savePendingReview as prepareClose};
