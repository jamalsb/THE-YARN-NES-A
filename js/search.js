/* The Yarn Nest article search: lightweight client-side full-text search. */
(function () {
  'use strict';
  function initSearch() {
    const header=document.querySelector('.header');
    const inner=header&&header.querySelector('.header-inner');
    if(!inner||document.querySelector('.yn-search'))return;
    const wrap=document.createElement('div');
    wrap.className='yn-search';
    wrap.innerHTML='<form class="yn-search-form" role="search"><label class="yn-search-label" for="yn-search-input">Search articles</label><input id="yn-search-input" type="search" placeholder="Search articles or topics..." autocomplete="off" aria-label="Search all articles"><button type="submit" aria-label="Search">Search</button></form><div class="yn-search-results" role="status" aria-live="polite" hidden></div>';
    const nav=inner.querySelector('.nav');
    if(nav)nav.insertAdjacentElement('afterend',wrap);else inner.appendChild(wrap);
    const form=wrap.querySelector('form'),input=wrap.querySelector('input'),results=wrap.querySelector('.yn-search-results');
    let indexPromise;
    function loadIndex(){if(!indexPromise)indexPromise=fetch('/search-index.json',{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error('Search index unavailable');return r.json();});return indexPromise;}
    function esc(v){return String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
    function excerpt(t,terms){const low=t.toLowerCase();let at=-1;for(const term of terms){const n=low.indexOf(term);if(n>=0&&(at<0||n<at))at=n;}const start=Math.max(0,(at<0?0:at)-55);return(start?'…':'')+t.slice(start,start+180).trim()+(start+180<t.length?'…':'');}
    async function search(){
      const q=input.value.trim().toLowerCase();results.hidden=false;
      if(q.length<2){results.innerHTML='<p class="yn-search-hint">Type at least 2 characters to search.</p>';return;}
      results.innerHTML='<p class="yn-search-hint">Searching articles…</p>';
      try{
        const data=await loadIndex(),terms=q.split(/\s+/).filter(Boolean);
        const found=data.map(item=>{const hay=(item.title+' '+item.text).toLowerCase();return{item,hits:terms.filter(t=>hay.includes(t)).length};})
          .filter(x=>x.hits===terms.length).sort((a,b)=>b.hits-a.hits).slice(0,8);
        if(!found.length){results.innerHTML='<p class="yn-search-hint">No articles found. Try another word or topic.</p>';return;}
        results.innerHTML='<p class="yn-search-count">'+found.length+' matching article'+(found.length===1?'':'s')+'</p>'+
          found.map(({item})=>'<a class="yn-search-result" href="'+esc(item.url)+'"><strong>'+esc(item.title)+'</strong><span>'+esc(excerpt(item.description||item.text,terms))+'</span><em>Read article →</em></a>').join('');
      }catch(e){results.innerHTML='<p class="yn-search-hint">Search is temporarily unavailable. Please try again shortly.</p>';}
    }
    form.addEventListener('submit',e=>{e.preventDefault();search();});
    let timer;input.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(search,180);});
    document.addEventListener('click',e=>{if(!wrap.contains(e.target))results.hidden=true;});
    input.addEventListener('focus',()=>{if(input.value.trim().length>=2)search();});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initSearch);else initSearch();
})();