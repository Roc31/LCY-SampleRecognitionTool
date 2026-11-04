import type {Dictionary, ReviewItems, WorkObject} from './types';
export const EMPTY_COLLECTION = {count:null,lower_bound:null,unit:'',evidence:'',member_ids:[]};
export function projectDocument(doc:ReviewItems, dictionary:Dictionary|null) {
  for (const o of doc.objects) {
    o.primary_t_id ??= null; o.candidate_t_ids ??=[]; o.boundary_scope ??='in_target';o.boundary_uncertain ??=false;
    o.extent_note ??='';o.collection ??=structuredClone(EMPTY_COLLECTION);o.parent_instance_id ??=null;o.material_appearance_note ??='';
    const t=dictionary?.types.find(t=>t.id===o.primary_t_id);
    const parent=o.primary_t_id ? dictionary?.compatible_t[o.primary_t_id] : null;
    o.compatible_t_ids=parent?[parent]:[];o.type_ids=o.primary_t_id?[o.primary_t_id,...o.compatible_t_ids]:[];
    o.o_id=t?.o_id??null;o.candidate_o_ids=[];o.mapping_status=o.primary_t_id?'classified':'unresolved';
    o.scope=o.boundary_scope==='in_target'?'within':o.boundary_scope==='spanning'?'partial':'uncertain';
    for (const a of o.attributes){a.evidence??='';a.item_review_status??='pending';}
  }
  for (const r of doc.relations) {
    r.roles??=[];r.branch??='default';r.checks??=[];r.correspondences??=[];
    r.participants=[...new Set(r.roles.flatMap(role=>(r.rv_id==='R4-4'?[...role.members].sort((a,b)=>(a.order??99999)-(b.order??99999)):role.members).map(m=>m.instance_id)))];
    r.context_dependency=r.participants.some(id=>doc.objects.find(o=>o.instance_id===id)?.boundary_scope==='out_context') || r.roles.some(role=>role.context_evidence_ids.some(id=>doc.context_evidence.find(e=>e.evidence_id===id)?.boundary_scope==='out_context'));
  }
  return doc;
}
export function newInstance(id:string):WorkObject {
  return {instance_id:id,observed_name:'',primary_t_id:null,candidate_t_ids:[],boundary_scope:'in_target',boundary_uncertain:false,
    extent_note:'',collection:structuredClone(EMPTY_COLLECTION),parent_instance_id:null,material_appearance_note:'',
    o_id:null,candidate_o_ids:[],type_ids:[],granularity:'single',scope:'within',regions:[],observation_status:'OBS',mapping_status:'unresolved',
    evidence:'',attributes:[],review_reason:'',item_review_status:'pending',deleted:false,origin:'human',physical_object_id:null};
}
