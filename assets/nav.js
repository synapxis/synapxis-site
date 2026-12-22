(function(){
var d=document.querySelector('.sx-dd');if(!d)return;
// 「事業内容と進め方」の下にサービスページへのリンクを足す（全ページ共通）
var s=d.querySelector('.sx-ddm a[href$="services.html"]');
if(s){var l=document.createElement('a');l.href=s.getAttribute('href').replace('services.html','forelight.html');l.textContent='Forelight（需要・経営シミュレーション）';
if(/\/forelight(\.html)?$/.test(location.pathname))l.setAttribute('aria-current','page');s.after(l);}
var b=d.querySelector('.sx-ddb');
function set(o){d.classList.toggle('open',o);b.setAttribute('aria-expanded',o?'true':'false');}
b.addEventListener('click',function(e){e.stopPropagation();set(!d.classList.contains('open'));});
document.addEventListener('click',function(e){if(!d.contains(e.target))set(false);});
document.addEventListener('keydown',function(e){if(e.key==='Escape'){set(false);b.focus();}});
d.addEventListener('focusout',function(e){if(!d.contains(e.relatedTarget))set(false);});
})();
