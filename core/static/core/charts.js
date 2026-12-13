/* رسوم أبعاد البيانية */
(function(){
var PH={baseline:'#64748b',training:'#1f7a6d',maintenance:'#b7791f'};
var PHL={baseline:'خط الأساس',training:'التدريب',maintenance:'المحافظة'};
function goal(cv){
  var d=JSON.parse(cv.getAttribute('data-goal'));var ann={crit:{type:'line',scaleID:'y',value:d.criterion,borderColor:'#d97706',borderDash:[6,4],borderWidth:2,label:{display:true,content:'معيار الإتقان '+d.criterion+'%',position:'start',font:{size:11}}}};
  for(var i=1;i<d.phases.length;i++){if(d.phases[i]!==d.phases[i-1])ann['p'+i]={type:'line',scaleID:'x',value:i-0.5,borderColor:'#333',borderWidth:1.5,label:{display:true,content:PHL[d.phases[i]],position:'end',font:{size:10}}};}
  var ds=Object.keys(PH).map(function(p){return{label:PHL[p],data:d.values.map(function(v,i){return d.phases[i]===p?v:null}),borderColor:PH[p],backgroundColor:PH[p],spanGaps:false,pointRadius:4,tension:0}});
  ds=ds.filter(function(x){return x.data.some(function(v){return v!==null})});
  new Chart(cv,{type:'line',data:{labels:d.labels,datasets:ds},options:{animation:false,plugins:{legend:{display:true,position:'bottom'},annotation:{annotations:ann}},scales:{y:{min:0,max:100,title:{display:true,text:'% استجابة مستقلة صحيحة'}}}}});
}
function beh(cv){
  var d=JSON.parse(cv.getAttribute('data-beh'));
  new Chart(cv,{type:d.measure==='int'?'line':'line',data:{labels:d.labels,datasets:[{label:d.name+' ('+d.mlabel+')',data:d.values,borderColor:'#c2410c',backgroundColor:'#c2410c',pointRadius:4,tension:0}]},options:{animation:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,title:{display:true,text:d.unit}}}}});
}
function plan(cv){
  var d=JSON.parse(cv.getAttribute('data-plan'));var ann={};
  if(d.split)ann.ph={type:'line',scaleID:'x',value:d.split-0.5,borderColor:'#333',borderWidth:2,label:{display:true,content:'بدء التدخل',position:'start'}};
  if(d.goal!==null&&d.goal!==undefined)ann.g={type:'line',scaleID:'y',value:d.goal,borderColor:'#d97706',borderDash:[6,4],borderWidth:2,label:{display:true,content:'الهدف',position:'end'}};
  if(d.base_mean!==null)ann.b={type:'line',scaleID:'y',value:d.base_mean,borderColor:'#94a3b8',borderDash:[3,3],borderWidth:1,label:{display:true,content:'متوسط خط الأساس',position:'start',font:{size:10}}};
  new Chart(cv,{type:'line',data:{labels:d.labels,datasets:[{label:'خط الأساس',data:d.baseline,borderColor:'#64748b',backgroundColor:'#64748b',pointRadius:4,spanGaps:false},{label:'التدخل',data:d.intervention,borderColor:'#1f7a6d',backgroundColor:'#1f7a6d',pointRadius:4,spanGaps:false}]},options:{animation:false,plugins:{legend:{position:'bottom'},annotation:{annotations:ann}},scales:{y:{beginAtZero:true,title:{display:true,text:d.unit}}}}});
}
function init(){if(!window.Chart)return;Chart.defaults.maintainAspectRatio=false;document.querySelectorAll('canvas[data-goal]').forEach(goal);document.querySelectorAll('canvas[data-beh]').forEach(beh);document.querySelectorAll('canvas[data-plan]').forEach(plan);}
if(document.readyState!=='loading')init();else document.addEventListener('DOMContentLoaded',init);
})();
