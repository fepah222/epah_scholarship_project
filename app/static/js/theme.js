(()=> {
  const root=document.documentElement;
  // Epah Scholarship uses one permanent light theme.
  root.dataset.theme='light';
  try { localStorage.removeItem('epah-scholarship-theme-v2'); } catch (_) {}
  document.addEventListener('DOMContentLoaded',()=>{
    const homeUrl='/';
    document.querySelectorAll('[data-back-button]').forEach(button=>{
      button.addEventListener('click',()=>{
        if(window.history.length>1) window.history.back();
        else window.location.assign(homeUrl);
      });
    });
    const languageKey='epah-scholarship-language';
    const switcher=document.querySelector('[data-language-switch]');
    const applyLanguage=(language)=>{
      const lang=language==='fr'?'fr':'en';
      document.documentElement.lang=lang;
      document.querySelectorAll('[data-en][data-fr]').forEach(node=>{
        node.textContent=node.dataset[lang];
      });
      if(switcher) switcher.value=lang;
      try{localStorage.setItem(languageKey,lang);}catch(_){}
    };
    let saved='en';
    try{saved=localStorage.getItem(languageKey)||'en';}catch(_){}
    applyLanguage(saved);
    if(switcher) switcher.addEventListener('change',()=>applyLanguage(switcher.value));
  });
})();