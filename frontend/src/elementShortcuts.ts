import {clearElementClipboard,copySelectedElement,deleteSelectedElement,elementClipboardToken,pasteElement} from './reviewActions';

/** Native copy/paste events support Ctrl+C/V without hijacking text editing. */
export function handleElementClipboardEvent(e:ClipboardEvent):boolean{
 if(e.defaultPrevented||!e.clipboardData)return false;
 const target=e.target instanceof Element?e.target:null;
 const editing=!!target?.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="dialog"]');
 if(editing||!!window.getSelection()?.toString()){
   if(e.type==='copy')clearElementClipboard();
   return false;
 }
 if(e.type==='copy'){
   if(!copySelectedElement())return false;
   e.clipboardData.setData('text/plain',elementClipboardToken());
   e.preventDefault();return true;
 }
 if(e.type==='paste'&&pasteElement(e.clipboardData.getData('text/plain'))){e.preventDefault();return true;}
 return false;
}

export function handleElementDeleteKey(e:KeyboardEvent):boolean{
 if(e.defaultPrevented||e.key!=='Delete'||e.repeat||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return false;
 const target=e.target instanceof Element?e.target:null;
 if(target?.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="dialog"]')||document.querySelector('[role="dialog"],dialog[open]')||window.getSelection()?.toString())return false;
 if(!deleteSelectedElement())return false;
 e.preventDefault();return true;
}
