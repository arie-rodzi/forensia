/* FORENSIA interface translation (English / Bahasa Melayu / Bahasa Indonesia).
   Only interface text is translated: exact phrases from i18n.json plus regex rules for generated sentences.
   Names, document contents and evidence values are never altered. */
(function(){
  const LANGS={en:"EN",ms:"BM",id:"ID"};
  const cookie=(document.cookie.match(/(?:^|; )fs_lang=([a-z]{2})/)||[])[1];
  const lang=LANGS[cookie]?cookie:"en";
  window.FS_LANG=lang;
  window.fsSetLang=function(l){ document.cookie=`fs_lang=${l};path=/;max-age=31536000;SameSite=Lax`; location.reload(); };
  if(lang==="en"){ window.T=s=>s; return; }
  let DICT={}, RULES=[];
  const tr=function(s){
    const t=s.trim(); if(!t) return s;
    let out=DICT[t];
    if(out===undefined){ for(const [re,rep] of RULES){ if(re.test(t)){ out=t.replace(re,rep); break; } } }
    if(out===undefined||out==="") return s;
    return s.replace(t,out);
  };
  window.T=tr;
  const SKIP=new Set(["SCRIPT","STYLE","TEXTAREA","CODE","PRE"]);
  function walk(root){
    const it=document.createTreeWalker(root,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT,null);
    let n=root;
    do{
      if(n.nodeType===3){ const p=n.parentNode; if(p&&!SKIP.has(p.nodeName)&&!(p.closest&&p.closest("[data-notr]"))){ const v=tr(n.nodeValue); if(v!==n.nodeValue) n.nodeValue=v; } }
      else if(n.nodeType===1){ for(const a of ["placeholder","title"]){ const v=n.getAttribute&&n.getAttribute(a); if(v){ const w=tr(v); if(w!==v) n.setAttribute(a,w); } } }
    }while((n=it.nextNode()));
  }
  fetch(document.currentScript?document.currentScript.dataset.dict:"/static/investigations/i18n.json").then(r=>r.json()).then(j=>{
    DICT=j[lang]||{}; RULES=((j.rules||{})[lang]||[]).map(([a,b])=>[new RegExp(a),b]);
    walk(document.body);
    document.title=document.title.split(" · ").map(x=>tr(x)).join(" · ");
    new MutationObserver(ms=>{ for(const m of ms){ if(m.type==="characterData"){ const v=tr(m.target.nodeValue); if(v!==m.target.nodeValue) m.target.nodeValue=v; }
      else m.addedNodes.forEach(x=>{ if(x.nodeType===3){ const v=tr(x.nodeValue); if(v!==x.nodeValue) x.nodeValue=v; } else if(x.nodeType===1) walk(x); }); } })
      .observe(document.body,{childList:true,subtree:true,characterData:true});
  });
})();
