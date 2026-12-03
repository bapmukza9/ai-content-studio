(() => {
 'use strict';
 const screens={home:'studioHome',blog:'blogApp',shorts:'shortsApp'};
 function route(mode,push=true){
  if(!screens[mode])mode='home';
  for(const [key,id] of Object.entries(screens))document.getElementById(id).classList.toggle('hidden',key!==mode);
  document.body.dataset.studio=mode;
  document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  document.title=mode==='home'?'콘텐츠 스튜디오':(mode==='shorts'?'쇼츠 제작':'블로그 작성')+' · 콘텐츠 스튜디오';
  if(push)history.pushState({studio:mode},'',mode==='home'?'/':'/'+mode);
  window.scrollTo(0,0);
  if(mode==='home')counts();
  if(mode==='shorts')window.dispatchEvent(new Event('shorts:open'));
 }
 function current(){return location.pathname==='/shorts'?'shorts':location.pathname==='/blog'?'blog':'home';}
 async function counts(){
  const results=await Promise.allSettled([fetch('/api/shorts/projects').then(r=>r.json()),fetch('/api/history').then(r=>r.json())]);
  document.getElementById('hubShortsCount').textContent=results[0].status==='fulfilled'?results[0].value.projects?.length??'—':'—';
  document.getElementById('hubBlogCount').textContent=results[1].status==='fulfilled'?results[1].value.documents?.length??'—':'—';
 }
 document.addEventListener('click',e=>{const link=e.target.closest('[data-studio-link]');if(!link||e.ctrlKey||e.metaKey||e.shiftKey)return;e.preventDefault();route(link.dataset.studioLink);});
 window.addEventListener('popstate',()=>route(current(),false));
 window.studioNavigate=mode=>route(mode);
 route(current(),false);
})();
