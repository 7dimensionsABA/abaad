/* لوحة التواصل بالصور الناطقة — مشتركة بين الجلسة الحية وصفحة الإعداد */
(function(){
var voices=[];
function loadVoices(){try{voices=speechSynthesis.getVoices().filter(function(v){return /^ar/i.test(v.lang)});}catch(e){voices=[]}}
if(window.speechSynthesis){loadVoices();speechSynthesis.onvoiceschanged=loadVoices;}
var audioCache={};
function tts(text){
  if(!window.speechSynthesis)return false;
  try{speechSynthesis.cancel();var u=new SpeechSynthesisUtterance(text);u.lang='ar-SA';
    var v=voices.filter(function(x){return /SA/i.test(x.lang)})[0]||voices[0];if(v)u.voice=v;u.rate=0.9;speechSynthesis.speak(u);return true;}catch(e){return false}
}
function playData(src){return new Promise(function(ok,no){var a=new Audio(src);a.onended=ok;a.onerror=no;var p=a.play();if(p&&p.catch)p.catch(no);});}
function getAudio(card){
  if(!card.audio)return Promise.resolve(null);
  if(card.audioData)return Promise.resolve(card.audioData);
  if(audioCache[card.id])return Promise.resolve(audioCache[card.id]);
  return fetch('/api/cards/'+card.id+'/audio/',{credentials:'same-origin'}).then(function(r){return r.json()}).then(function(j){audioCache[card.id]=j.audio;return j.audio;});
}
/* الصوت المسجّل أولاً، وإن تعذر تشغيله يُستخدم صوت الجهاز */
function speak(card){
  return getAudio(card).then(function(src){return src?playData(src):Promise.reject();}).catch(function(){
    if(!tts(card.label)&&window.toast)toast('لا يوجد صوت عربي على هذا الجهاز — سجّل صوتاً للبطاقة',false);
  });
}
function speakSeq(cards){
  if(!cards.length)return;
  if(cards.every(function(c){return c.audio})){
    var i=0;(function next(){if(i>=cards.length)return;getAudio(cards[i++]).then(playData).then(next).catch(function(){tts(cards.map(function(c){return c.label}).join(' '))});})();
  }else tts(cards.map(function(c){return c.label}).join(' '));
}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function cardHtml(c,extra){return '<button type="button" class="ccard c-'+c.cat+(c.hidden?' hid':'')+'" data-id="'+c.id+'"'+(extra||'')+'>'+(c.image?'<img src="'+c.image+'" alt="">':'<span class="ph">🖼️</span>')+'<span>'+esc(c.label)+'</span></button>';}
/* تصغير الصورة في الجهاز قبل الرفع: 256px بخلفية بيضاء */
function shrink(file,size){return new Promise(function(ok,no){var r=new FileReader();r.onload=function(){var im=new Image();im.onload=function(){var m=size||256,sc=Math.min(1,m/Math.max(im.width,im.height)),cv=document.createElement('canvas');cv.width=Math.max(1,Math.round(im.width*sc));cv.height=Math.max(1,Math.round(im.height*sc));var x=cv.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,cv.width,cv.height);x.drawImage(im,0,0,cv.width,cv.height);ok(cv.toDataURL('image/jpeg',0.82));};im.onerror=no;im.src=r.result;};r.onerror=no;r.readAsDataURL(file);});}
window.BoardKit={tts:tts,speak:speak,speakSeq:speakSeq,cardHtml:cardHtml,shrink:shrink,esc:esc,hasArabicVoice:function(){return voices.length>0}};
})();
