/* رسوم أبعاد البيانية */
(function(){
var PH={baseline:'#64748b',training:'#1f7a6d',maintenance:'#b7791f'};
var PHL={baseline:'خط الأساس',training:'التدريب',maintenance:'المحافظة'};
function goal(cv){
  var d=JSON.parse(cv.getAttribute('data-goal'));var num=d.unit!==undefined;var ann={};
  if(d.criterion!==null&&d.criterion!==undefined)ann.crit={type:'line',scaleID:'y',value:d.criterion,borderColor:'#d97706',borderDash:[6,4],borderWidth:2,label:{display:true,content:num?('الهدف '+d.criterion+' '+(d.unit||'')):('معيار الإتقان '+d.criterion+'%'),position:'start',font:{size:11}}};
  for(var i=1;i<d.phases.length;i++){if(d.phases[i]!==d.phases[i-1])ann['p'+i]={type:'line',scaleID:'x',value:i-0.5,borderColor:'#333',borderWidth:1.5,label:{display:true,content:PHL[d.phases[i]],position:'end',font:{size:10}}};}
  var ds=Object.keys(PH).map(function(p){return{label:PHL[p],data:d.values.map(function(v,i){return d.phases[i]===p?v:null}),borderColor:PH[p],backgroundColor:PH[p],spanGaps:false,pointRadius:4,tension:0}});
  ds=ds.filter(function(x){return x.data.some(function(v){return v!==null})});
  cv._chart=new Chart(cv,{type:'line',data:{labels:d.labels,datasets:ds},options:{animation:false,plugins:{legend:{display:true,position:'bottom'},annotation:{annotations:ann}},scales:{y:num?{beginAtZero:true,title:{display:true,text:d.ylabel||''}}:{min:0,max:100,title:{display:true,text:d.ylabel||'% استجابة مستقلة صحيحة'}}}}});
}
function beh(cv){
  var d=JSON.parse(cv.getAttribute('data-beh'));
  var ds=d.baseline?[{label:'قبل التدخل',data:d.baseline,borderColor:'#64748b',backgroundColor:'#64748b',pointRadius:4,spanGaps:false,tension:0},{label:'بعد التدخل',data:d.intervention,borderColor:'#1f7a6d',backgroundColor:'#1f7a6d',pointRadius:4,spanGaps:false,tension:0}].filter(function(x){return x.data.some(function(v){return v!==null})}):[{label:d.name+' ('+d.mlabel+')',data:d.values,borderColor:'#c2410c',backgroundColor:'#c2410c',pointRadius:4,tension:0}];
  var ann={};var k=d.baseline?d.intervention.findIndex(function(v){return v!==null}):-1;if(k>0)ann.ph={type:'line',scaleID:'x',value:k-0.5,borderColor:'#333',borderWidth:2,label:{display:true,content:'بدء التدخل',position:'start'}};
  new Chart(cv,{type:'line',data:{labels:d.labels,datasets:ds},options:{animation:false,plugins:{legend:{display:ds.length>1,position:'bottom'},annotation:{annotations:ann}},scales:{y:{beginAtZero:true,title:{display:true,text:d.unit}}}}});
}
function plan(cv){
  var d=JSON.parse(cv.getAttribute('data-plan'));var ann={};
  (d.events||[]).forEach(function(e,k){ann['e'+k]={type:'line',scaleID:'x',value:e.i-0.5,borderColor:e.kind==='phase'?'#333':'#7c3aed',borderWidth:e.kind==='phase'?2:1.5,borderDash:e.kind==='phase'?[]:[4,4],label:{display:true,content:e.label,position:e.kind==='phase'?'start':'end',backgroundColor:e.kind==='phase'?'rgba(51,51,51,.85)':'rgba(124,58,237,.85)',font:{size:10}}};});if(d.split)ann.ph={type:'line',scaleID:'x',value:d.split-0.5,borderColor:'#333',borderWidth:2,label:{display:true,content:'بدء التدخل',position:'start'}};
  if(d.goal!==null&&d.goal!==undefined)ann.g={type:'line',scaleID:'y',value:d.goal,borderColor:'#d97706',borderDash:[6,4],borderWidth:2,label:{display:true,content:'الهدف',position:'end'}};
  if(d.base_mean!==null)ann.b={type:'line',scaleID:'y',value:d.base_mean,borderColor:'#94a3b8',borderDash:[3,3],borderWidth:1,label:{display:true,content:'متوسط خط الأساس',position:'start',font:{size:10}}};
  new Chart(cv,{type:'line',data:{labels:d.labels,datasets:[{label:'خط الأساس',data:d.baseline,borderColor:'#64748b',backgroundColor:'#64748b',pointRadius:4,spanGaps:true},{label:'التدخل',data:d.intervention,borderColor:'#1f7a6d',backgroundColor:'#1f7a6d',pointRadius:4,spanGaps:true}].concat(d.aim?[{label:'خط الهدف',data:d.aim,borderColor:'#d97706',borderDash:[6,4],borderWidth:1.5,pointRadius:0,spanGaps:true}]:[]).concat(d.replacement?[{label:'السلوك البديل: '+d.replacement.name+(d.replacement.unit!==d.unit?' ('+d.replacement.unit+')':''),data:d.replacement.values,borderColor:'#2563eb',backgroundColor:'#2563eb',pointStyle:'triangle',pointRadius:5,borderWidth:2,spanGaps:true,yAxisID:(d.replacement.unit!==d.unit?'y2':'y')}]:[])},options:{animation:false,plugins:{legend:{position:'bottom'},annotation:{annotations:ann}},scales:Object.assign({y:{beginAtZero:true,title:{display:true,text:d.unit}}},(d.replacement&&d.replacement.unit!==d.unit)?{y2:{position:'right',beginAtZero:true,grid:{drawOnChartArea:false},title:{display:true,text:'البديل: '+d.replacement.unit}}}:{})}});
}
function pref(cv,data){
  var d=data||JSON.parse(cv.getAttribute('data-pref'));
  var col=d.values.map(function(v){return v>=80?'#1f9d55':(v>=50?'#d99a1e':'#94a3b8')});
  return new Chart(cv,{type:'bar',data:{labels:d.labels,datasets:[{label:d.measure||'نسبة الاختيار %',data:d.values,backgroundColor:col,borderRadius:6}]},
    options:{animation:false,maintainAspectRatio:false,plugins:{legend:{display:false},annotation:{annotations:{h:{type:'line',scaleID:'y',value:80,borderColor:'#1f9d55',borderDash:[5,4],borderWidth:1.5,label:{display:true,content:'80% تفضيل عالٍ',position:'end',font:{size:10}}}}}},
      scales:{y:{min:0,max:100,title:{display:true,text:d.measure||'% مرات الاختيار من مرات العرض'}},x:{ticks:{font:{size:13},maxRotation:45,autoSkip:false}}}}});
}
function reg(cv){
  var d=JSON.parse(cv.getAttribute('data-reg'));
  new Chart(cv,{data:{labels:d.labels,datasets:[
    {type:'bar',label:'نسبة الحضور %',data:d.rate,backgroundColor:d.rate.map(function(v){return v===null?'rgba(31,157,85,.35)':(v>=80?'rgba(31,157,85,.35)':(v>=50?'rgba(217,154,30,.4)':'rgba(214,69,69,.35)'))}),borderRadius:5,order:2},
    {type:'line',label:'متوسط الأداء المستقل %',data:d.perf,borderColor:'#1f7a6d',backgroundColor:'#1f7a6d',pointRadius:4,spanGaps:true,tension:.2,order:1}]},
    options:{animation:false,plugins:{legend:{position:'bottom'}},scales:{y:{min:0,max:100,title:{display:true,text:'%'}}}}});
}
function draw(cv){if(cv._drawn||!window.Chart)return;cv._drawn=true;if(cv.hasAttribute('data-goal'))goal(cv);}
var SKEY='abaad_charts_open';
function opened(){try{return JSON.parse(localStorage.getItem(SKEY)||'{}')}catch(e){return{}}}
function remember(k,v){try{var o=opened();if(v)o[k]=1;else delete o[k];localStorage.setItem(SKEY,JSON.stringify(o));}catch(e){}}
function setupDetails(){
  var o=opened();
  document.querySelectorAll('details.chartdet').forEach(function(d){
    if(o[d.dataset.key]||o.__all)d.open=true;
    d.addEventListener('toggle',function(){if(d.open)d.querySelectorAll('canvas[data-goal]').forEach(draw);remember(d.dataset.key,d.open);syncAll();});
    if(d.open)d.querySelectorAll('canvas[data-goal]').forEach(draw);
  });
  syncAll();
}
function syncAll(){var b=document.getElementById('charts-all');if(!b)return;var ds=[].slice.call(document.querySelectorAll('details.chartdet'));if(!ds.length){b.style.display='none';return;}b.textContent=ds.every(function(d){return d.open})?'إخفاء كل الرسوم البيانية':'إظهار كل الرسوم البيانية';}
window.AbaadCharts={
  goal:function(cv,data){if(data)cv.setAttribute('data-goal',JSON.stringify(data));if(cv._chart){cv._chart.destroy();}cv._drawn=false;draw(cv);},
  pref:function(cv,data){return pref(cv,data);},
  toggleAll:function(){var ds=[].slice.call(document.querySelectorAll('details.chartdet'));var open=!ds.every(function(d){return d.open});ds.forEach(function(d){d.open=open;});}
};
function init(){if(!window.Chart)return;Chart.defaults.maintainAspectRatio=false;document.querySelectorAll('canvas[data-goal]:not([data-lazy])').forEach(draw);setupDetails();document.querySelectorAll('canvas[data-beh]').forEach(beh);document.querySelectorAll('canvas[data-plan]').forEach(plan);document.querySelectorAll('canvas[data-pref]').forEach(function(c){pref(c)});document.querySelectorAll('canvas[data-reg]').forEach(reg);}
if(document.readyState!=='loading')init();else document.addEventListener('DOMContentLoaded',init);
})();
