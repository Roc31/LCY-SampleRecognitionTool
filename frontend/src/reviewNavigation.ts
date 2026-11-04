export const STAGE_LABEL={unreviewed:'未复核',first_reviewed:'一次复核',second_reviewed:'二次复核'};
let visible:string[]=[];
export function setReviewNavigation(ids:string[]){visible=ids;}
export function getReviewNavigation(){return [...visible];}
export function nextReviewId(ids:string[],current:string,stages:Record<string,string|undefined>){
 const at=ids.indexOf(current),ordered=[...ids.slice(at+1),...ids.slice(0,Math.max(0,at))];
 return ordered.find(id=>id!==current&&stages[id]==='first_reviewed');
}
